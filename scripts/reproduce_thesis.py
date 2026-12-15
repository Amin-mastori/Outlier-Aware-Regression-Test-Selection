"""Capture numeric replay evidence and rebuild the thesis results from it."""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

import numpy as np
from scipy import __version__ as scipy_version
from scipy.sparse import csr_matrix
from sklearn import __version__ as sklearn_version

from outlier_aware_rts.data import CoverageMatrix, TestCaseFeatures
from outlier_aware_rts.evaluation.comparison import BudgetComparison, compare_at_equal_budgets
from scripts import run_dbscan_outlier_sensitivity as sweep
from scripts import run_littleproxy_budget_comparison as budget
from scripts.final_budget_replay import replay
from scripts.run_defects4j_cli_pilot import REPOSITORY
from scripts.thesis_replay_report import render

PACKAGE = REPOSITORY / "experiments/thesis-reproduction"
EQUAL = REPOSITORY / "experiments/final-budget-comparison"
SENSITIVITY = REPOSITORY / "experiments/dbscan-outlier-sensitivity"
DEFAULT_INPUTS = PACKAGE / "reference-inputs.json.gz"
EQUAL_COHORTS = ("defects4j_cli", "littleproxy_holdout")


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _digest(value: object) -> str:
    return budget._sha(_canonical(value))


def _plan_digests() -> dict[str, str]:
    return {
        "equal_budget": budget._sha((EQUAL / "plan.json").read_bytes()),
        "sensitivity": budget._sha((SENSITIVITY / "plan.json").read_bytes()),
    }


def _numeric_versions() -> dict[str, str]:
    return {"numpy": np.__version__, "scipy": scipy_version, "scikit-learn": sklearn_version}


def _coverage_patterns(coverage: CoverageMatrix) -> dict[str, Any]:
    """Count executable lines with identical coverage membership."""
    columns = coverage.matrix.tocsc()
    members = (
        tuple(int(index) for index in columns.indices[start:end])
        for start, end in zip(columns.indptr[:-1], columns.indptr[1:], strict=True)
    )
    counts = Counter(members)
    return {
        "test_ids": coverage.test_ids,
        "patterns": [
            (signature, multiplicity) for signature, multiplicity in sorted(counts.items())
        ],
    }


def _restore_coverage(evidence: dict[str, Any]) -> CoverageMatrix:
    test_ids = evidence["test_ids"]
    rows: list[int] = []
    cols: list[int] = []
    first = 0
    previous: tuple[int, ...] | None = None
    for signature, count in evidence["patterns"]:
        members = tuple(signature)
        if (
            count <= 0
            or members != tuple(sorted(set(members)))
            or any(index < 0 or index >= len(test_ids) for index in members)
            or (previous is not None and previous >= members)
        ):
            raise ValueError("Invalid coverage membership evidence.")
        for row in members:
            rows.extend([row] * count)
            cols.extend(range(first, first + count))
        first += count
        previous = members
    return CoverageMatrix(
        test_ids=test_ids,
        entity_ids=[f"line-{index}" for index in range(first)],
        matrix=csr_matrix(
            (np.ones(len(rows), dtype=np.bool_), (rows, cols)),
            shape=(len(test_ids), first),
        ),
    )


def _freeze_case(
    case: sweep.Case,
    archived: bytes,
    archive_history: dict[str, dict[str, int]],
    matrix_id: str,
) -> dict[str, Any]:
    if case.reference_evaluation is None:
        raise ValueError(f"Missing recorded evaluation for {case.name}.")
    evidence = _json(case.reference_evaluation)
    digest = evidence.get("selections_sha256", evidence.get("selection_sha256"))
    if digest != case.reference_selection_digest:
        raise ValueError(f"The recorded outcomes do not match the saved plan for {case.name}.")

    if case.cohort == "defects4j_cli":
        observed = {
            test: budget._RecordedResult.model_validate(value)
            for test, value in evidence["target_results"].items()
        }
        rates = {
            row.test_id: Fraction(row.historical_failures, row.historical_executions or 1)
            for row in case.features
        }
    else:
        observed, _ = budget._read_job_results(archived, case.name)
        rates = {
            test: Fraction(archive_history[test]["failures"], archive_history[test]["executions"])
            for test in case.coverage.test_ids
        }

    native_reference = case.reference.model_copy(
        update={"runs": tuple(sweep._native_runs(case.reference).values())}
    )
    return {
        "cohort": case.cohort,
        "name": case.name,
        "revision": case.revision,
        "reference_selection_sha256": case.reference_selection_digest,
        "coverage": matrix_id,
        "features": [feature.model_dump(mode="json") for feature in case.features],
        "recorded_executed_classes": len(observed),
        "recorded_failing_classes": sum(row.failed for row in observed.values()),
        "candidate_outcomes": {
            test: observed[test].model_dump(mode="json")
            for test in case.coverage.test_ids
            if test in observed
        },
        "failure_rates": {test: [rate.numerator, rate.denominator] for test, rate in rates.items()},
        "native_reference": native_reference.model_dump(mode="json"),
        "equal_comparison_sha256": (
            _digest(case.reference.model_dump(mode="json"))
            if case.cohort in EQUAL_COHORTS
            else None
        ),
    }


def _capture(args: argparse.Namespace) -> None:
    plans = _plan_digests()
    published = _json(EQUAL / "reference-results.json")
    if plans["equal_budget"] != published["plan_sha256"]:
        raise ValueError("The equal-budget protocol differs from its reference results.")

    config = _json(EQUAL / "plan.json")["littleproxy"]
    with ZipFile(args.rtptorrent) as archive:
        archived = archive.read(config["executions_member"])
    if budget._sha(archived) != config["executions_sha256"]:
        raise ValueError("The LittleProxy observations have an unexpected digest.")
    history_file = (REPOSITORY / config["duration_anchor_cohort"]).with_name(
        "history-reference.json"
    )
    archive_history = _json(history_file)["failure_history"]
    cases = sweep._cli_cases(
        args.defects4j_run, published["defects4j_cli"]["cases"], plans["equal_budget"]
    )
    cases.extend(
        sweep._proxy_cases(
            args, published["littleproxy_holdout"]["cases"], plans["equal_budget"], config
        )
    )
    matrices = {}
    evidence = []
    for case in cases:
        patterns = _coverage_patterns(case.coverage)
        identifier = _digest(patterns)
        matrices[identifier] = patterns
        evidence.append(_freeze_case(case, archived, archive_history, identifier))

    fixture = {
        "schema_version": 1,
        "plan_digests": plans,
        "numeric_versions": _numeric_versions(),
        "coverage_membership_counts": matrices,
        "cases": evidence,
    }
    compressed = gzip.compress(_canonical(fixture) + b"\n", compresslevel=9, mtime=0)
    args.output_file.parent.mkdir(parents=True, exist_ok=True)
    with args.output_file.open("xb") as stream:
        stream.write(compressed)
    print(f"Captured {len(cases)} cases in {len(compressed):,} bytes.")
    print(f"Input SHA-256 {budget._sha(compressed)}")


def _equal_summary(
    rows: list[dict[str, Any]], random_repetitions: int
) -> dict[str, dict[str, dict[str, int | float]]]:
    grouped: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["method"], row["budget_percent"]].append(row)

    summary: dict[str, dict[str, dict[str, int | float]]] = {}
    for (method, percent), runs in grouped.items():
        draw_count = random_repetitions if method == "random" else 1
        completed = [row for row in runs if row["completed_failed_tests"] is not None]
        duration_known = [row for row in runs if row["recorded_budget_overrun"] is not None]
        summary.setdefault(method, {})[str(percent)] = {
            "runs": len(runs),
            "known_prefixes": len(completed),
            "known_full_selection_durations": len(duration_known),
            "full_selection_overruns": sum(
                row["recorded_budget_overrun"] for row in duration_known
            ),
            "failed_classes_completed_per_draw": round(
                sum(len(row["completed_failed_tests"]) for row in completed) / draw_count, 6
            ),
            "cases_with_failure_completed_per_draw": round(
                sum(bool(row["completed_failed_tests"]) for row in completed) / draw_count, 6
            ),
        }
    return summary


def _csv_text(rows: list[dict[str, Any]]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


@dataclass(frozen=True, slots=True)
class ReplayCase:
    """One historical target and its separate recorded evaluation outcomes."""

    case: sweep.Case
    observations: dict[str, budget._RecordedResult]
    recorded_failing_classes: int
    failure_rates: dict[str, Fraction]
    equal_comparison_sha256: str | None


def load_replay_cases(inputs: Path) -> tuple[str, tuple[ReplayCase, ...]]:
    """Load verified numeric evidence shared by the thesis replays."""

    compressed = inputs.read_bytes()
    fixture = json.loads(gzip.decompress(compressed))
    if fixture["schema_version"] != 1 or fixture["plan_digests"] != _plan_digests():
        raise ValueError("The replay inputs differ from the current experiment protocols.")
    if fixture["numeric_versions"] != _numeric_versions():
        raise ValueError("Run the replay with the locked numeric dependencies.")

    coverage = {}
    for identifier, patterns in fixture["coverage_membership_counts"].items():
        if identifier != _digest(patterns):
            raise ValueError("A coverage membership profile has an unexpected digest.")
        coverage[identifier] = _restore_coverage(patterns)

    cases = []
    for entry in fixture["cases"]:
        case = sweep.Case(
            cohort=entry["cohort"],
            name=entry["name"],
            revision=entry["revision"],
            coverage=coverage[entry["coverage"]],
            features=tuple(TestCaseFeatures.model_validate(row) for row in entry["features"]),
            reference=BudgetComparison.model_validate(entry["native_reference"]),
            reference_selection_digest=entry["reference_selection_sha256"],
        )
        observed = {
            test: budget._RecordedResult.model_validate(result)
            for test, result in entry["candidate_outcomes"].items()
        }
        cases.append(
            ReplayCase(
                case=case,
                observations=observed,
                recorded_failing_classes=entry["recorded_failing_classes"],
                failure_rates={
                    test: Fraction(*rate) for test, rate in entry["failure_rates"].items()
                },
                equal_comparison_sha256=entry["equal_comparison_sha256"],
            )
        )
    return budget._sha(compressed), tuple(cases)


def _replay(args: argparse.Namespace) -> None:
    input_digest, cases = load_replay_cases(args.inputs)
    plan = sweep.SweepPlan.model_validate_json((SENSITIVITY / "plan.json").read_bytes())
    equal_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    sweep_rows = []
    case_counts: dict[str, int] = defaultdict(int)
    failure_counts: dict[str, int] = defaultdict(int)
    identities: dict[str, list[tuple[str, str]]] = defaultdict(list)
    repetitions = _json(EQUAL / "plan.json")["comparison"]["random_repetitions"]
    for entry in cases:
        case, observed = entry.case, entry.observations
        identities[case.cohort].append((case.name, case.revision))
        case_counts[case.cohort] += 1
        failure_counts[case.cohort] += entry.recorded_failing_classes
        if case.cohort in EQUAL_COHORTS:
            comparison = compare_at_equal_budgets(
                case.coverage,
                case.features,
                settings=case.reference.settings,
                failure_rates_when_no_change=entry.failure_rates,
            )
            if _digest(comparison.model_dump(mode="json")) != entry.equal_comparison_sha256:
                raise ValueError(f"The full equal-budget selection differs for {case.name}.")
            equal_rows[case.cohort].extend(replay(comparison, observed))
        frozen = sweep._freeze(case, plan)
        rows, _ = sweep._score_grid(frozen, observed, plan.reference)
        sweep_rows.extend(rows)

    equal = {cohort: _equal_summary(equal_rows[cohort], repetitions) for cohort in EQUAL_COHORTS}
    sensitivity = sweep._summarize(sweep_rows)
    sensitivity_csv = _csv_text(sensitivity)
    if args.verify_published:
        published = _json(EQUAL / "reference-results.json")
        for cohort, identifier, revision in (
            ("defects4j_cli", "bug", "buggy_revision"),
            ("littleproxy_holdout", "job", "target_revision"),
        ):
            expected_cases = [
                (row[identifier], row[revision]) for row in published[cohort]["cases"]
            ]
            if (
                identities[cohort] != expected_cases
                or equal[cohort] != published[cohort]["metrics"]
            ):
                raise ValueError(f"The published equal-budget results differ for {cohort}.")
        registered = _json(REPOSITORY / "experiments/littleproxy-history-fallback/cohort.json")
        expected_prior = [
            (row["job"]["job_id"], row["job"]["revision"]) for row in registered["targets"]
        ]
        if identities["littleproxy_prior_failures"] != expected_prior:
            raise ValueError("The earlier LittleProxy jobs differ from the registered cohort.")
        expected_csv = (SENSITIVITY / "reference-results.csv").read_text(encoding="utf-8")
        if sensitivity_csv != expected_csv:
            raise ValueError("The published DBSCAN sensitivity results differ.")

    output: Path = args.output_directory
    output.mkdir(parents=True, exist_ok=False)
    budget._write_new(output / "equal-budget-metrics.json", equal)
    (output / "dbscan-sensitivity.csv").write_text(sensitivity_csv, encoding="utf-8", newline="\n")
    figures = render(output, equal, sensitivity, case_counts, failure_counts, plan)
    if args.verify_published:
        table = (output / "tables.md").read_bytes()
        if table != (PACKAGE / "tables.md").read_bytes():
            raise ValueError("The published reproduction tables differ.")

    budget._write_new(
        output / "verification.json",
        {
            "input_sha256": input_digest,
            "input_cases": len(cases),
            "equal_budget_selections": sum(len(rows) for rows in equal_rows.values()),
            "sensitivity_policy_replays": 2 * len(sweep_rows),
            "verified_published_results": args.verify_published,
            "figures": figures,
            "numeric_versions": _numeric_versions(),
        },
    )
    print(f"Replayed {len(cases)} cases at {len(plan.grid())} DBSCAN settings.")
    if args.verify_published:
        print("The published equal-budget metrics, sensitivity cells, and tables match.")
    print(f"Generated {len(figures)} figures in {output}.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    capture = modes.add_parser("capture", help="Build replay evidence from existing study outputs.")
    for name in (
        "defects4j-run",
        "littleproxy-holdout",
        "littleproxy-reference",
        "coverage",
        "manifest",
        "rtptorrent",
        "output-file",
    ):
        capture.add_argument(f"--{name}", type=Path, required=True)
    run = modes.add_parser("replay", help="Recompute metrics, tables, and figures offline.")
    run.add_argument("--inputs", type=Path, default=DEFAULT_INPUTS)
    run.add_argument("--output-directory", type=Path, required=True)
    run.add_argument("--verify-published", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.mode == "capture":
            _capture(args)
        else:
            _replay(args)
    except (OSError, KeyError, ValueError, BadZipFile) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
