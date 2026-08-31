"""Materialize validated RTPTorrent replay evidence as a coverage artifact."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from scipy.sparse import csr_matrix, load_npz, save_npz

from outlier_aware_rts.data import (
    CoverageMatrix,
    PerTestCoverageCase,
    build_jacoco_line_coverage_matrix,
    load_per_test_coverage_manifest,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_SCHEMA_VERSION = 1
REPLAY_RESULT_SCHEMA_VERSION = 3

DEFAULT_JOB_ID = "job-133623203"
DEFAULT_REPLAY_ROOT = REPOSITORY_ROOT / "data/interim/rtptorrent/1.1/replays" / DEFAULT_JOB_ID
DEFAULT_MANIFEST_PATH = DEFAULT_REPLAY_ROOT / "per-test-coverage/inputs/test-classes.csv"
DEFAULT_REPLAY_DIRECTORY = DEFAULT_REPLAY_ROOT / "per-test-coverage/runs-v3-tls12"
DEFAULT_OUTPUT_DIRECTORY = (
    REPOSITORY_ROOT / "data/processed/rtptorrent/1.1" / DEFAULT_JOB_ID / "per-test-line-coverage-v1"
)

SOURCE_CONTRACT_FIELDS = (
    "subject_commit",
    "job_id",
    "replay_image",
    "maven_cache_volume",
    "jacoco_version",
    "java_tool_options",
)


@dataclass(frozen=True, slots=True)
class _MaterializationPlan:
    """Validated matrix and deterministic artifact metadata."""

    coverage: CoverageMatrix
    metadata: dict[str, object]
    rows: tuple[dict[str, object], ...]
    exclusions: tuple[dict[str, object], ...]


def _resolve_repository_path(path: Path) -> Path:
    """Resolve a CLI path relative to the repository root."""

    if path.is_absolute():
        return path.resolve()
    return (REPOSITORY_ROOT / path).resolve()


def _portable_path(path: Path) -> str:
    """Return a repository-relative path when possible."""

    resolved = path.resolve()
    try:
        return resolved.relative_to(REPOSITORY_ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def _require_mapping(
    value: object,
    *,
    field_name: str,
) -> dict[str, object]:
    """Require a JSON object."""

    if not isinstance(value, dict):
        raise TypeError(f"{field_name} must be a JSON object")
    return cast(dict[str, object], value)


def _require_text(
    value: object,
    *,
    field_name: str,
) -> str:
    """Require normalized non-empty text."""

    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")

    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name} must not be empty")
    return normalized


def _require_integer(
    value: object,
    *,
    field_name: str,
) -> int:
    """Require a non-negative JSON integer."""

    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise TypeError(
            f"{field_name} must be a non-negative integer",
        )
    return value


def _require_boolean(
    value: object,
    *,
    field_name: str,
) -> bool:
    """Require a JSON boolean."""

    if not isinstance(value, bool):
        raise TypeError(f"{field_name} must be a boolean")
    return value


def _load_json_object(path: Path) -> dict[str, object]:
    """Load one UTF-8 JSON object."""

    loaded: object = json.loads(
        path.read_text(encoding="utf-8"),
    )
    return _require_mapping(
        loaded,
        field_name=path.name,
    )


def _write_json(
    path: Path,
    value: object,
) -> None:
    """Write deterministic human-readable UTF-8 JSON."""

    path.write_text(
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _sha256(path: Path) -> str:
    """Calculate a file SHA-256 digest in bounded chunks."""

    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_files(directory: Path) -> tuple[Path, ...]:
    """Return deterministic files excluding the checksum manifest."""

    return tuple(
        sorted(
            (
                path
                for path in directory.rglob("*")
                if (path.is_file() and path.name != "SHA256SUMS")
            ),
            key=lambda path: path.relative_to(directory).as_posix(),
        ),
    )


def _write_checksums(directory: Path) -> None:
    """Write portable SHA-256 evidence for every artifact file."""

    lines = [
        (f"{_sha256(path)}  {path.relative_to(directory).as_posix()}")
        for path in _artifact_files(directory)
    ]
    (directory / "SHA256SUMS").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


def _verify_checksums(directory: Path) -> bool:
    """Verify the exact relative file set and all digests."""

    checksum_path = directory / "SHA256SUMS"
    if not checksum_path.is_file():
        return False

    recorded: dict[str, str] = {}
    for line in checksum_path.read_text(
        encoding="utf-8",
    ).splitlines():
        parts = line.split("  ", maxsplit=1)
        if len(parts) != 2:
            return False

        digest, relative_name = parts
        relative_path = Path(relative_name)
        if (
            len(digest) != 64
            or relative_path.is_absolute()
            or ".." in relative_path.parts
            or relative_name in recorded
        ):
            return False

        recorded[relative_name] = digest

    observed = {path.relative_to(directory).as_posix(): path for path in _artifact_files(directory)}
    if set(recorded) != set(observed):
        return False

    return all(
        _sha256(observed[relative_name]) == digest for relative_name, digest in recorded.items()
    )


def _outcome_matches_manifest(
    case: PerTestCoverageCase,
    surefire: dict[str, object],
) -> bool:
    """Recompute the replay outcome contract."""

    return (
        _require_integer(
            surefire.get("tests"),
            field_name="surefire.tests",
        )
        == case.recorded_test_methods
        and _require_integer(
            surefire.get("failures"),
            field_name="surefire.failures",
        )
        == case.recorded_failures
        and _require_integer(
            surefire.get("errors"),
            field_name="surefire.errors",
        )
        == case.recorded_errors
        and _require_integer(
            surefire.get("skipped"),
            field_name="surefire.skipped",
        )
        == case.recorded_skipped
        and _require_boolean(
            surefire.get("failed"),
            field_name="surefire.failed",
        )
        == case.recorded_failed
    )


def _validate_manifest_identity(
    case: PerTestCoverageCase,
    manifest_case: dict[str, object],
) -> None:
    """Require replay metadata to identify the manifest case."""

    if (
        _require_integer(
            manifest_case.get("index"),
            field_name="manifest_case.index",
        )
        != case.index
    ):
        raise ValueError("replay manifest index mismatch")

    if (
        _require_text(
            manifest_case.get("test_name"),
            field_name="manifest_case.test_name",
        )
        != case.test_name
    ):
        raise ValueError("replay test name mismatch")

    if (
        _require_text(
            manifest_case.get("output_key"),
            field_name="manifest_case.output_key",
        )
        != case.output_key
    ):
        raise ValueError("replay output key mismatch")


def _build_plan(
    *,
    manifest_path: Path,
    replay_directory: Path,
) -> _MaterializationPlan:
    """Validate replay evidence and build the eligible matrix."""

    manifest = load_per_test_coverage_manifest(
        manifest_path,
    )

    rows: list[dict[str, object]] = []
    exclusions: list[dict[str, object]] = []
    report_paths: list[Path] = []
    source_contract: dict[str, str] | None = None

    for case in manifest.cases:
        case_directory = replay_directory / case.output_key
        result_path = case_directory / "result.json"
        checksum_path = case_directory / "SHA256SUMS"
        report_path = case_directory / "jacoco-report/jacoco.xml"

        if not _verify_checksums(case_directory):
            raise ValueError(
                f"replay checksum verification failed: {case.output_key}",
            )

        result = _load_json_object(result_path)

        if (
            _require_integer(
                result.get("schema_version"),
                field_name="schema_version",
            )
            != REPLAY_RESULT_SCHEMA_VERSION
        ):
            raise ValueError(
                f"replay schema mismatch: {case.output_key}",
            )

        if (
            _require_text(
                result.get("status"),
                field_name="status",
            )
            != "complete"
        ):
            raise ValueError(
                f"replay is not complete: {case.output_key}",
            )

        if (
            _require_integer(
                result.get("maven_exit_code"),
                field_name="maven_exit_code",
            )
            != 0
        ):
            raise ValueError(
                f"replay Maven exit is non-zero: {case.output_key}",
            )

        manifest_case = _require_mapping(
            result.get("manifest_case"),
            field_name="manifest_case",
        )
        _validate_manifest_identity(
            case,
            manifest_case,
        )

        current_source_contract = {
            field_name: _require_text(
                result.get(field_name),
                field_name=field_name,
            )
            for field_name in SOURCE_CONTRACT_FIELDS
        }
        if source_contract is None:
            source_contract = current_source_contract
        elif current_source_contract != source_contract:
            raise ValueError(
                "replay source configuration is inconsistent",
            )

        surefire = _require_mapping(
            result.get("surefire"),
            field_name="surefire",
        )
        coverage_summary = _require_mapping(
            result.get("coverage"),
            field_name="coverage",
        )

        outcome_matches = _outcome_matches_manifest(
            case,
            surefire,
        )
        recorded_outcome_flag = _require_boolean(
            result.get("outcome_matches_manifest"),
            field_name="outcome_matches_manifest",
        )
        if recorded_outcome_flag is not outcome_matches:
            raise ValueError(
                f"replay outcome flag mismatch: {case.output_key}",
            )

        covered_entities = _require_integer(
            coverage_summary.get("covered_entities"),
            field_name="coverage.covered_entities",
        )
        n_entities = _require_integer(
            coverage_summary.get("n_entities"),
            field_name="coverage.n_entities",
        )
        if n_entities == 0 or covered_entities > n_entities:
            raise ValueError(
                f"invalid coverage cardinality: {case.output_key}",
            )

        if (
            _require_integer(
                coverage_summary.get("n_tests"),
                field_name="coverage.n_tests",
            )
            != 1
        ):
            raise ValueError(
                f"invalid coverage row count: {case.output_key}",
            )

        expected_eligibility = outcome_matches and covered_entities > 0
        recorded_eligibility = _require_boolean(
            result.get("coverage_eligible"),
            field_name="coverage_eligible",
        )
        if recorded_eligibility is not expected_eligibility:
            raise ValueError(
                f"replay coverage eligibility flag mismatch: {case.output_key}",
            )

        if not report_path.is_file():
            raise ValueError(
                f"missing JaCoCo report: {case.output_key}",
            )

        evidence_manifest_sha256 = _sha256(
            checksum_path,
        )
        common_case_metadata: dict[str, object] = {
            "manifest_index": case.index,
            "test_id": case.test_name,
            "output_key": case.output_key,
            "covered_entities": covered_entities,
            "recorded_failed": case.recorded_failed,
            "evidence_manifest_sha256": (evidence_manifest_sha256),
        }

        if recorded_eligibility:
            row = {
                "row_index": len(rows),
                **common_case_metadata,
            }
            rows.append(row)
            report_paths.append(report_path)
        else:
            reason = "outcome-mismatch" if not outcome_matches else "zero-coverage"
            exclusions.append(
                {
                    **common_case_metadata,
                    "reason": reason,
                },
            )

    if source_contract is None:
        raise ValueError("manifest contains no replay cases")

    coverage = build_jacoco_line_coverage_matrix(
        test_ids=tuple(str(row["test_id"]) for row in rows),
        report_paths=tuple(report_paths),
    )

    observed_row_counts = [int(value) for value in coverage.matrix.getnnz(axis=1)]
    for position, observed_count in enumerate(
        observed_row_counts,
    ):
        expected_count = int(
            rows[position]["covered_entities"],
        )
        if observed_count != expected_count:
            raise ValueError(
                f"materialized coverage count mismatch: {rows[position]['output_key']}",
            )

    matrix_metadata: dict[str, object] = {
        "file": "matrix.npz",
        "test_ids_file": "test-ids.json",
        "entity_ids_file": "entity-ids.json",
        "format": coverage.matrix.format,
        "dtype": str(coverage.matrix.dtype),
        "n_tests": coverage.n_tests,
        "n_entities": coverage.n_entities,
        "nnz": int(coverage.matrix.nnz),
        "density": (coverage.matrix.nnz / (coverage.n_tests * coverage.n_entities)),
    }

    metadata: dict[str, object] = {
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "status": "complete",
        "artifact_type": ("jacoco-line-coverage-matrix"),
        "source": {
            "manifest_path": _portable_path(
                manifest_path,
            ),
            "replay_directory": _portable_path(
                replay_directory,
            ),
            "replay_result_schema_version": (REPLAY_RESULT_SCHEMA_VERSION),
            **source_contract,
        },
        "eligibility_contract": {
            "outcome_matches_manifest": True,
            "minimum_covered_entities": 1,
        },
        "manifest_case_count": manifest.n_cases,
        "included_case_count": len(rows),
        "excluded_case_count": len(exclusions),
        "rows": rows,
        "exclusions": exclusions,
        "matrix": matrix_metadata,
    }

    return _MaterializationPlan(
        coverage=coverage,
        metadata=metadata,
        rows=tuple(rows),
        exclusions=tuple(exclusions),
    )


def _serialized_matrix_matches(
    directory: Path,
    coverage: CoverageMatrix,
) -> bool:
    """Return whether serialized identifiers and CSR data match."""

    test_ids: object = json.loads(
        (directory / "test-ids.json").read_text(
            encoding="utf-8",
        ),
    )
    entity_ids: object = json.loads(
        (directory / "entity-ids.json").read_text(
            encoding="utf-8",
        ),
    )

    if test_ids != list(coverage.test_ids):
        return False
    if entity_ids != list(coverage.entity_ids):
        return False

    loaded = csr_matrix(
        load_npz(directory / "matrix.npz"),
    )
    return (
        loaded.shape == coverage.matrix.shape
        and loaded.dtype == coverage.matrix.dtype
        and (loaded != coverage.matrix).nnz == 0
    )


def _is_complete(
    directory: Path,
    plan: _MaterializationPlan,
) -> bool:
    """Recognize a complete configuration-matching artifact."""

    if not directory.is_dir():
        return False
    if not _verify_checksums(directory):
        return False

    try:
        if (
            _load_json_object(
                directory / "metadata.json",
            )
            != plan.metadata
        ):
            return False

        return _serialized_matrix_matches(
            directory,
            plan.coverage,
        )
    except Exception:
        return False


def _write_artifact(
    directory: Path,
    plan: _MaterializationPlan,
) -> None:
    """Write and verify one complete artifact directory."""

    save_npz(
        directory / "matrix.npz",
        plan.coverage.matrix,
        compressed=True,
    )
    _write_json(
        directory / "test-ids.json",
        list(plan.coverage.test_ids),
    )
    _write_json(
        directory / "entity-ids.json",
        list(plan.coverage.entity_ids),
    )
    _write_json(
        directory / "metadata.json",
        plan.metadata,
    )
    _write_checksums(directory)

    if not _is_complete(directory, plan):
        raise ValueError(
            "written coverage artifact failed verification",
        )


def _publish_artifact(
    output_directory: Path,
    plan: _MaterializationPlan,
) -> str:
    """Atomically publish or safely resume an artifact."""

    if output_directory.exists():
        if _is_complete(output_directory, plan):
            print(
                "materialization_skipped_complete: true",
                flush=True,
            )
            return "skipped"

        raise ValueError(
            f"incomplete or invalid final coverage artifact exists: {output_directory}",
        )

    output_directory.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    incomplete_root = output_directory.parent / ".incomplete"
    incomplete_root.mkdir(
        parents=True,
        exist_ok=True,
    )
    temporary_directory = Path(
        tempfile.mkdtemp(
            prefix=f"{output_directory.name}.",
            dir=incomplete_root,
        ),
    )

    try:
        _write_artifact(
            temporary_directory,
            plan,
        )
        temporary_directory.rename(output_directory)
    except Exception as error:
        (temporary_directory / "FAILED").write_text(
            f"{type(error).__name__}: {error}\n",
            encoding="utf-8",
        )
        raise RuntimeError(
            "coverage materialization failed; incomplete "
            f"evidence retained at {temporary_directory}",
        ) from error

    print("materialization_completed: true", flush=True)
    return "completed"


def _parse_arguments(
    arguments: Sequence[str] | None = None,
) -> argparse.Namespace:
    """Parse deterministic materialization arguments."""

    parser = argparse.ArgumentParser(
        description=(
            "Materialize eligible RTPTorrent JaCoCo replays as a checksummed CSR artifact."
        ),
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST_PATH,
    )
    parser.add_argument(
        "--replay-directory",
        type=Path,
        default=DEFAULT_REPLAY_DIRECTORY,
    )
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=DEFAULT_OUTPUT_DIRECTORY,
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Atomically publish the validated artifact.",
    )
    return parser.parse_args(arguments)


def _run(arguments: Sequence[str] | None = None) -> int:
    """Validate inputs and optionally publish the artifact."""

    options = _parse_arguments(arguments)
    manifest_path = _resolve_repository_path(
        options.manifest,
    )
    replay_directory = _resolve_repository_path(
        options.replay_directory,
    )
    output_directory = _resolve_repository_path(
        options.output_directory,
    )

    mode = "execute" if options.execute else "plan"
    print("mode:", mode)
    print("manifest:", manifest_path)
    print("replay_directory:", replay_directory)
    print("output_directory:", output_directory)

    plan = _build_plan(
        manifest_path=manifest_path,
        replay_directory=replay_directory,
    )

    print(
        "manifest_cases:",
        plan.metadata["manifest_case_count"],
    )
    print("included_cases:", len(plan.rows))
    print("excluded_cases:", len(plan.exclusions))
    print("matrix_shape:", plan.coverage.matrix.shape)
    print("matrix_nnz:", plan.coverage.matrix.nnz)
    print("matrix_dtype:", plan.coverage.matrix.dtype)

    for exclusion in plan.exclusions:
        print(
            "excluded_case:",
            exclusion["manifest_index"],
            "| output_key:",
            exclusion["output_key"],
            "| reason:",
            exclusion["reason"],
        )

    print("preflight_valid: true")

    if not options.execute:
        return 0

    outcome = _publish_artifact(
        output_directory,
        plan,
    )
    print("materialization_outcome:", outcome)
    print("execution_complete: true")
    return 0


def main() -> None:
    """Run the CLI and convert validation failures to exit codes."""

    try:
        exit_code = _run()
    except Exception as error:
        print(
            f"coverage_materialization_error: {error}",
            file=sys.stderr,
        )
        exit_code = 1

    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
