"""Freeze LittleProxy selections before assessing their recorded target outcomes."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import subprocess
import zipfile
from collections import defaultdict
from collections.abc import Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from statistics import mean
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sklearn import __version__ as sklearn_version

from outlier_aware_rts.data import (
    CoverageMatrix,
    TestCaseFeatures,
    load_coverage_artifact,
    load_per_test_coverage_manifest,
)
from outlier_aware_rts.evaluation.comparison import (
    BudgetComparison,
    ComparisonSettings,
    compare_at_equal_budgets,
)
from outlier_aware_rts.features.durations import DurationEstimator, DurationJob, DurationProfile


class _ResultsIdentity(BaseModel):
    member: str
    member_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class _Provenance(BaseModel):
    schema_version: Literal[1]
    mode: Literal["reconstructed_historical_revision"]
    source: DurationJob
    target: DurationJob
    ci_precedence: Literal["unverified", "verified"]
    rtptorrent: _ResultsIdentity
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class _DurationProfileReference(BaseModel):
    estimator: DurationEstimator
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    original_ci_completion_verified: Literal[False] = False


class _FrozenSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    mode: Literal["controlled_reconstruction"] = "controlled_reconstruction"
    provenance: _Provenance
    coverage_checksum_sha256: str
    coverage_artifact_includes_only_eligible_source_replays: Literal[True] = True
    changed_paths: tuple[str, ...]
    sklearn_version: str
    comparison: BudgetComparison
    duration_profile: _DurationProfileReference | None = None


class _RecordedResult(BaseModel):
    failed: bool
    seconds: float = Field(ge=0, allow_inf_nan=False)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _changed_paths(repository: Path, revision: str) -> tuple[str, ...]:
    result = subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "-C",
            str(repository),
            "diff",
            "--name-only",
            "-z",
            "--no-renames",
            f"{revision}^",
            revision,
            "--",
        ],
        capture_output=True,
        check=True,
    )
    return tuple(sorted(path for path in result.stdout.decode("utf-8").split("\0") if path))


def _feature_inputs(
    coverage: CoverageMatrix, manifest_path: Path, changes: tuple[str, ...]
) -> tuple[CoverageMatrix, list[TestCaseFeatures]]:
    manifest = load_per_test_coverage_manifest(manifest_path)
    case_by_test = {case.test_name: case for case in manifest.cases}
    if not set(coverage.test_ids).issubset(case_by_test):
        raise ValueError("historical coverage includes tests absent from the source-job manifest")

    changed = set(changes)
    changed_lines = {
        i
        for i, entity in enumerate(coverage.entity_ids)
        if f"src/main/java/{entity.rsplit(':', 1)[0]}" in changed
    }
    row_ptr = coverage.matrix.indptr
    retained: list[int] = []
    features: list[TestCaseFeatures] = []
    for i, test_id in enumerate(coverage.test_ids):
        case = case_by_test[test_id]
        if case.recorded_duration_seconds <= 0.0:
            continue
        change_hits = sum(
            index in changed_lines for index in coverage.matrix.indices[row_ptr[i] : row_ptr[i + 1]]
        )
        retained.append(i)
        features.append(
            TestCaseFeatures(
                test_id=test_id,
                historical_executions=1,
                historical_failures=int(case.recorded_failed),
                builds_since_last_failure=0 if case.recorded_failed else None,
                change_impact_score=change_hits / len(changed_lines) if changed_lines else 0.0,
                estimated_duration_seconds=case.recorded_duration_seconds,
            )
        )
    selected_coverage = CoverageMatrix(
        test_ids=[coverage.test_ids[i] for i in retained],
        entity_ids=coverage.entity_ids,
        matrix=coverage.matrix[retained],
    )
    return selected_coverage, features


def _apply_duration_profile(
    features: list[TestCaseFeatures],
    provenance: _Provenance,
    path: Path,
    estimator: DurationEstimator,
) -> tuple[list[TestCaseFeatures], _DurationProfileReference, float]:
    raw = path.read_bytes()
    profile = DurationProfile.model_validate_json(raw)
    anchor_costs = {f.test_id: f.estimated_duration_seconds for f in features}
    if (
        profile.source_jobs[0] != provenance.source
        or profile.target != provenance.target
        or profile.source_manifest_sha256 != provenance.manifest_sha256
        or profile.rtptorrent_member_sha256 != provenance.rtptorrent.member_sha256
        or profile.anchor_costs != anchor_costs
    ):
        raise ValueError("duration profile does not match the same source, target, and test roster")
    costs = profile.estimate(estimator)
    recosted = [
        f.model_copy(update={"estimated_duration_seconds": costs[f.test_id]}) for f in features
    ]
    return (
        recosted,
        _DurationProfileReference(estimator=estimator, sha256=_sha(raw)),
        profile.reference_seconds,
    )


def _select(args: argparse.Namespace) -> _FrozenSelection:
    provenance = _Provenance.model_validate_json(args.provenance.read_bytes())
    if (
        provenance.source.revision == provenance.target.revision
        or provenance.source.build_id == provenance.target.build_id
        or provenance.source.job_id == provenance.target.job_id
    ):
        raise ValueError("selection requires coverage from a separate source revision and build")
    if _sha(args.manifest.read_bytes()) != provenance.manifest_sha256:
        raise ValueError("source-job manifest does not match replay provenance")
    artifact = load_coverage_artifact(args.coverage)
    source = artifact.metadata.get("source")
    if not isinstance(source, Mapping) or (
        source.get("subject_commit") != provenance.source.revision
        or source.get("job_id") != f"job-{provenance.source.job_id}"
    ):
        raise ValueError("coverage artifact is not from the source job and revision")
    changes = _changed_paths(args.repository, provenance.target.revision)
    coverage, features = _feature_inputs(artifact.coverage, args.manifest, changes)
    profile_reference = None
    budget_reference = args.budget_reference_seconds
    if args.duration_profile is not None:
        features, profile_reference, anchor_reference = _apply_duration_profile(
            features, provenance, args.duration_profile, args.duration_estimator
        )
        if budget_reference is None:
            budget_reference = anchor_reference
    return _FrozenSelection(
        duration_profile=profile_reference,
        provenance=provenance,
        coverage_checksum_sha256=_sha((args.coverage / "SHA256SUMS").read_bytes()),
        changed_paths=changes,
        sklearn_version=sklearn_version,
        comparison=compare_at_equal_budgets(
            coverage,
            features,
            settings=ComparisonSettings(
                cluster_coverage_fill=args.cluster_coverage_fill,
                dbscan_change_relevance=args.dbscan_change_relevance,
                change_relevance_per_second=args.change_relevance_per_second,
                budget_reference_total_seconds=budget_reference,
            ),
        ),
    )


def _target_results(
    archive: Path, provenance: _Provenance
) -> tuple[dict[str, _RecordedResult], int]:
    with zipfile.ZipFile(archive) as source:
        raw = source.read(provenance.rtptorrent.member)
    if _sha(raw) != provenance.rtptorrent.member_sha256:
        raise ValueError("result archive does not match the frozen selection provenance")
    return _read_job_results(raw, provenance.target.job_id)


def _read_job_results(raw: bytes, job_id: str) -> tuple[dict[str, _RecordedResult], int]:
    target: dict[str, _RecordedResult] = {}
    seen: set[str] = set()
    skipped_classes = 0
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as records:
        for row in csv.DictReader(records):
            if row["travisJobId"] != job_id:
                continue
            name = row["testName"]
            if name in seen:
                raise ValueError(f"duplicate target-job class: {name}")
            seen.add(name)
            methods, skipped = int(row["count"]), int(row["skipped"])
            failures, errors = int(row["failures"]), int(row["errors"])
            if min(methods, skipped, failures, errors) < 0 or skipped + failures + errors > methods:
                raise ValueError(f"inconsistent target-job outcome counts: {name}")
            if methods == skipped:
                skipped_classes += 1
            else:
                target[name] = _RecordedResult(
                    failed=failures + errors > 0, seconds=float(row["duration"])
                )
    if not target:
        raise ValueError("target job has no observed test outcomes in the archive")
    return target, skipped_classes


def _recorded_prefix(
    order: Sequence[str],
    target: dict[str, _RecordedResult],
    budget: Fraction,
) -> tuple[str, ...] | None:
    """Simulate sequential execution with the frozen order and recorded durations."""
    completed: list[str] = []
    for test_id in order:
        observed = target.get(test_id)
        if observed is None:
            return None
        duration = Fraction(str(observed.seconds))
        if duration > budget:
            break
        completed.append(test_id)
        budget -= duration
    return tuple(completed)


def _metrics(
    plan: _FrozenSelection,
    target: dict[str, _RecordedResult],
    skipped_classes: int,
) -> dict[str, object]:
    comparison = plan.comparison
    pool = comparison.cost_seconds_by_test
    failures = {name for name, result in target.items() if result.failed}
    groups: dict[tuple[int, str], list[dict[str, object]]] = defaultdict(list)
    details: list[dict[str, object]] = []
    for run in comparison.runs:
        selected = set(run.test_ids)
        if not selected.issubset(pool) or len(selected) != len(run.test_ids):
            raise ValueError("frozen plan has invalid or duplicate test IDs")
        estimated = sum((Fraction(str(pool[name])) for name in selected), Fraction(0))
        if estimated > Fraction(str(run.budget_seconds)) or not math.isclose(
            run.estimated_seconds, float(estimated), rel_tol=0.0, abs_tol=1e-9
        ):
            raise ValueError("frozen plan violates its estimated-time budget")
        found = selected & failures
        missing = selected - target.keys()
        observed = (
            None
            if missing
            else sum((Fraction(str(target[name].seconds)) for name in selected), Fraction(0))
        )
        prefix = _recorded_prefix(run.test_ids, target, Fraction(str(run.budget_seconds)))
        prefix_failed = sorted(failures.intersection(prefix)) if prefix is not None else None
        row = {
            **run.model_dump(mode="json"),
            "selected_count": len(selected),
            "detected_failed_tests": sorted(found),
            "failed_test_recall": len(found) / len(failures) if failures else None,
            "historical_line_coverage": run.historical_covered_lines
            / comparison.historical_line_count,
            "missing_target_outcomes": sorted(missing),
            "recorded_target_seconds": float(observed) if observed is not None else None,
            "recorded_budget_overrun": (
                observed > Fraction(str(run.budget_seconds)) if observed is not None else None
            ),
            "recorded_prefix_test_ids": prefix,
            "recorded_prefix_detected_failed_tests": prefix_failed,
            "recorded_prefix_failed_test_recall": (
                len(prefix_failed) / len(failures)
                if prefix_failed is not None and failures
                else None
            ),
        }
        groups[run.budget_percent, run.method].append(row)
        details.append(row)

    summaries: list[dict[str, object]] = []
    for (percent, method), rows in sorted(groups.items()):
        summaries.append(
            {
                "budget_percent": percent,
                "budget_seconds": rows[0]["budget_seconds"],
                "method": method,
                "runs": len(rows),
                "mean_selected_count": _mean_available(rows, "selected_count"),
                "mean_failed_test_recall": _mean_available(rows, "failed_test_recall"),
                "mean_estimated_seconds": _mean_available(rows, "estimated_seconds"),
                "mean_recorded_target_seconds": _mean_available(rows, "recorded_target_seconds"),
                "mean_historical_line_coverage": _mean_available(rows, "historical_line_coverage"),
                "mean_recorded_prefix_failed_test_recall": _mean_available(
                    rows, "recorded_prefix_failed_test_recall"
                ),
                "runs_with_known_recorded_prefix": sum(
                    row["recorded_prefix_test_ids"] is not None for row in rows
                ),
                "runs_with_complete_target_durations": sum(
                    row["recorded_target_seconds"] is not None for row in rows
                ),
                "recorded_budget_overruns": sum(
                    row["recorded_budget_overrun"] is True for row in rows
                ),
            }
        )
    return {
        "duration_fit": _duration_fit(pool, target),
        "target_executed_classes": len(target),
        "target_fully_skipped_classes": skipped_classes,
        "target_failed_classes": sorted(failures),
        "failed_classes_outside_candidate_pool": sorted(failures - pool.keys()),
        "metrics": summaries,
        "runs": details,
    }


def _duration_fit(
    costs: Mapping[str, float],
    target: Mapping[str, _RecordedResult],
) -> dict[str, int | float | None]:
    observed = [(cost, target[key].seconds) for key, cost in costs.items() if key in target]
    return {
        "matched_tests": len(observed),
        "mean_absolute_error_seconds": (
            mean(abs(estimate - actual) for estimate, actual in observed) if observed else None
        ),
        "underestimated_tests": sum(estimate < actual for estimate, actual in observed),
    }


def _mean_available(rows: Sequence[dict[str, object]], field: str) -> float | None:
    values = [float(value) for row in rows if isinstance(value := row[field], (int, float))]
    return mean(values) if values else None


def _write_new(path: Path, report: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    select = modes.add_parser(
        "select", help="Freeze selections without opening a target result archive"
    )
    for key in ("coverage", "manifest", "provenance", "repository", "output"):
        select.add_argument(f"--{key}", type=Path, required=True)
    select.add_argument(
        "--cluster-coverage-fill",
        action="store_true",
        help="Include the optional cluster-member coverage fill variant.",
    )
    select.add_argument(
        "--budget-reference-seconds",
        type=float,
        help="Keep the absolute caps tied to this suite duration.",
    )
    select.add_argument(
        "--dbscan-change-relevance",
        action="store_true",
        help="Include the change-relevance selector with DBSCAN tie-breaking.",
    )
    select.add_argument(
        "--change-relevance-per-second",
        action="store_true",
        help="Include standalone and DBSCAN rankings by change relevance per estimated second.",
    )
    select.add_argument("--duration-profile", type=Path)
    select.add_argument("--duration-estimator", choices=("median", "p90"))
    evaluate = modes.add_parser(
        "evaluate", help="Compare frozen classes with archived target outcomes"
    )
    for key in ("selection", "rtptorrent", "output"):
        evaluate.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.mode == "select" and (args.duration_profile is None) != (
        args.duration_estimator is None
    ):
        parser.error("--duration-profile and --duration-estimator must be used together")
    if args.mode == "select" and args.budget_reference_seconds is not None:
        if not math.isfinite(args.budget_reference_seconds) or args.budget_reference_seconds <= 0:
            parser.error("--budget-reference-seconds must be finite and positive")
    try:
        if args.mode == "select":
            plan = _select(args)
            _write_new(args.output, plan.model_dump(mode="json"))
            print(f"Frozen {len(plan.comparison.runs)} selections at {args.output}")
        else:
            raw = args.selection.read_bytes()
            plan = _FrozenSelection.model_validate_json(raw)
            observed, skipped = _target_results(args.rtptorrent, plan.provenance)
            report = {
                "schema_version": 1,
                "mode": plan.mode,
                "selection_sha256": _sha(raw),
                "duration_profile": (
                    plan.duration_profile.model_dump() if plan.duration_profile else None
                ),
                **_metrics(plan, observed, skipped),
            }
            _write_new(args.output, report)
            print(f"Evaluation written to {args.output}")
    except (
        OSError,
        KeyError,
        ValueError,
        csv.Error,
        zipfile.BadZipFile,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
