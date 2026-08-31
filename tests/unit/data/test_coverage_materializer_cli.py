"""Integration tests for RTPTorrent coverage materialization."""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix, load_npz

from outlier_aware_rts.data import (
    PerTestCoverageCase,
    load_per_test_coverage_manifest,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPOSITORY_ROOT / "scripts/materialize_rtptorrent_coverage.py"

MANIFEST_FIELDS = (
    "index",
    "test_name",
    "source_path",
    "recorded_duration_seconds",
    "recorded_test_methods",
    "recorded_failures",
    "recorded_errors",
    "recorded_skipped",
    "recorded_failed",
)


@dataclass(frozen=True, slots=True)
class _Fixture:
    """Paths and stable case identifiers for one CLI fixture."""

    manifest_path: Path
    replay_directory: Path
    output_directory: Path
    output_keys: tuple[str, ...]


def _write_json(
    path: Path,
    value: object,
) -> None:
    """Write stable fixture JSON."""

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
    """Return the SHA-256 digest of one fixture file."""

    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _write_checksums(directory: Path) -> None:
    """Write checksums for the exact fixture file set."""

    paths = sorted(
        (path for path in directory.rglob("*") if (path.is_file() and path.name != "SHA256SUMS")),
        key=lambda path: path.relative_to(directory).as_posix(),
    )
    lines = [(f"{_sha256(path)}  {path.relative_to(directory).as_posix()}") for path in paths]
    (directory / "SHA256SUMS").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


def _write_manifest(path: Path) -> None:
    """Write eligible, outcome-mismatch, and empty cases."""

    path.parent.mkdir(parents=True)
    rows = (
        {
            "index": "0",
            "test_name": "org.example.AlphaTest",
            "source_path": ("src/test/java/org/example/AlphaTest.java"),
            "recorded_duration_seconds": "0.25",
            "recorded_test_methods": "1",
            "recorded_failures": "0",
            "recorded_errors": "0",
            "recorded_skipped": "0",
            "recorded_failed": "False",
        },
        {
            "index": "1",
            "test_name": "org.example.BetaTest",
            "source_path": ("src/test/java/org/example/BetaTest.java"),
            "recorded_duration_seconds": "0.50",
            "recorded_test_methods": "1",
            "recorded_failures": "1",
            "recorded_errors": "0",
            "recorded_skipped": "0",
            "recorded_failed": "True",
        },
        {
            "index": "2",
            "test_name": "org.example.GammaTest",
            "source_path": ("src/test/java/org/example/GammaTest.java"),
            "recorded_duration_seconds": "0.00",
            "recorded_test_methods": "1",
            "recorded_failures": "0",
            "recorded_errors": "0",
            "recorded_skipped": "1",
            "recorded_failed": "False",
        },
    )

    with path.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as destination:
        writer = csv.DictWriter(
            destination,
            fieldnames=MANIFEST_FIELDS,
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def _write_jacoco_report(
    path: Path,
    *,
    covered_lines: frozenset[int],
) -> None:
    """Write a two-entity JaCoCo report."""

    path.parent.mkdir(parents=True)
    root = ET.Element(
        "report",
        {"name": "fixture"},
    )
    package = ET.SubElement(
        root,
        "package",
        {"name": "org/example"},
    )
    source = ET.SubElement(
        package,
        "sourcefile",
        {"name": "Subject.java"},
    )

    for line_number in (10, 20):
        is_covered = line_number in covered_lines
        ET.SubElement(
            source,
            "line",
            {
                "nr": str(line_number),
                "mi": "0" if is_covered else "1",
                "ci": "1" if is_covered else "0",
            },
        )

    ET.SubElement(
        root,
        "counter",
        {
            "type": "LINE",
            "missed": str(2 - len(covered_lines)),
            "covered": str(len(covered_lines)),
        },
    )
    ET.ElementTree(root).write(
        path,
        encoding="unicode",
    )


def _write_replay_case(
    replay_directory: Path,
    case: PerTestCoverageCase,
    *,
    observed_failures: int,
    observed_skipped: int,
    outcome_matches_manifest: bool,
    coverage_eligible: bool,
    covered_lines: frozenset[int],
) -> None:
    """Write one checksummed schema-v3 replay fixture."""

    case_directory = replay_directory / case.output_key
    case_directory.mkdir(parents=True)

    report_path = case_directory / "jacoco-report/jacoco.xml"
    _write_jacoco_report(
        report_path,
        covered_lines=covered_lines,
    )

    result = {
        "schema_version": 3,
        "status": "complete",
        "subject_commit": "a" * 40,
        "job_id": "fixture-job",
        "replay_image": "fixture-image@sha256:" + "b" * 64,
        "maven_cache_volume": "fixture-cache",
        "jacoco_version": "0.8.12",
        "java_tool_options": "-Dfixture=true",
        "maven_exit_code": 0,
        "manifest_case": {
            "index": case.index,
            "test_name": case.test_name,
            "output_key": case.output_key,
        },
        "outcome_matches_manifest": (outcome_matches_manifest),
        "coverage_eligible": coverage_eligible,
        "surefire": {
            "tests": 1,
            "failures": observed_failures,
            "errors": 0,
            "skipped": observed_skipped,
            "failed": observed_failures > 0,
        },
        "coverage": {
            "n_tests": 1,
            "n_entities": 2,
            "covered_entities": len(covered_lines),
            "matrix_dtype": "bool",
            "jacoco_exec_bytes": 1,
        },
    }
    _write_json(
        case_directory / "result.json",
        result,
    )
    _write_checksums(case_directory)


def _create_fixture(tmp_path: Path) -> _Fixture:
    """Create a complete three-case replay fixture."""

    manifest_path = tmp_path / "inputs/test-classes.csv"
    replay_directory = tmp_path / "replays"
    output_directory = tmp_path / "processed/coverage"

    _write_manifest(manifest_path)
    manifest = load_per_test_coverage_manifest(
        manifest_path,
    )
    alpha, beta, gamma = manifest.cases

    _write_replay_case(
        replay_directory,
        alpha,
        observed_failures=0,
        observed_skipped=0,
        outcome_matches_manifest=True,
        coverage_eligible=True,
        covered_lines=frozenset({10}),
    )
    _write_replay_case(
        replay_directory,
        beta,
        observed_failures=0,
        observed_skipped=0,
        outcome_matches_manifest=False,
        coverage_eligible=False,
        covered_lines=frozenset({10}),
    )
    _write_replay_case(
        replay_directory,
        gamma,
        observed_failures=0,
        observed_skipped=1,
        outcome_matches_manifest=True,
        coverage_eligible=False,
        covered_lines=frozenset(),
    )

    return _Fixture(
        manifest_path=manifest_path,
        replay_directory=replay_directory,
        output_directory=output_directory,
        output_keys=tuple(case.output_key for case in manifest.cases),
    )


def _run_cli(
    fixture: _Fixture,
    *arguments: str,
    output_directory: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the materializer against one fixture."""

    selected_output = fixture.output_directory if output_directory is None else output_directory
    return subprocess.run(
        (
            sys.executable,
            str(SCRIPT_PATH),
            "--manifest",
            str(fixture.manifest_path),
            "--replay-directory",
            str(fixture.replay_directory),
            "--output-directory",
            str(selected_output),
            *arguments,
        ),
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_plan_validates_without_writing(
    tmp_path: Path,
) -> None:
    fixture = _create_fixture(tmp_path)

    completed = _run_cli(fixture)

    assert completed.returncode == 0
    assert "mode: plan" in completed.stdout
    assert "manifest_cases: 3" in completed.stdout
    assert "included_cases: 1" in completed.stdout
    assert "excluded_cases: 2" in completed.stdout
    assert "matrix_shape: (1, 2)" in completed.stdout
    assert "matrix_nnz: 1" in completed.stdout
    assert "reason: outcome-mismatch" in completed.stdout
    assert "reason: zero-coverage" in completed.stdout
    assert "preflight_valid: true" in completed.stdout
    assert completed.stderr == ""
    assert not fixture.output_directory.exists()


def test_execute_publishes_checksummed_artifact(
    tmp_path: Path,
) -> None:
    fixture = _create_fixture(tmp_path)

    completed = _run_cli(
        fixture,
        "--execute",
    )

    assert completed.returncode == 0, completed.stderr
    assert "materialization_completed: true" in completed.stdout
    assert "materialization_outcome: completed" in completed.stdout
    assert "execution_complete: true" in completed.stdout
    assert completed.stderr == ""

    expected_files = {
        "SHA256SUMS",
        "entity-ids.json",
        "matrix.npz",
        "metadata.json",
        "test-ids.json",
    }
    observed_files = {path.name for path in fixture.output_directory.iterdir() if path.is_file()}
    assert observed_files == expected_files

    matrix = csr_matrix(
        load_npz(
            fixture.output_directory / "matrix.npz",
        ),
    )
    assert matrix.shape == (1, 2)
    assert matrix.dtype == np.dtype(np.bool_)
    assert matrix.nnz == 1
    np.testing.assert_array_equal(
        matrix.toarray(),
        np.array([[True, False]]),
    )

    test_ids = json.loads(
        (fixture.output_directory / "test-ids.json").read_text(encoding="utf-8"),
    )
    entity_ids = json.loads(
        (fixture.output_directory / "entity-ids.json").read_text(encoding="utf-8"),
    )
    metadata = json.loads(
        (fixture.output_directory / "metadata.json").read_text(encoding="utf-8"),
    )

    assert test_ids == ["org.example.AlphaTest"]
    assert entity_ids == [
        "org/example/Subject.java:10",
        "org/example/Subject.java:20",
    ]
    assert metadata["schema_version"] == 1
    assert metadata["manifest_case_count"] == 3
    assert metadata["included_case_count"] == 1
    assert metadata["excluded_case_count"] == 2
    assert [exclusion["manifest_index"] for exclusion in metadata["exclusions"]] == [1, 2]
    assert [exclusion["reason"] for exclusion in metadata["exclusions"]] == [
        "outcome-mismatch",
        "zero-coverage",
    ]

    checksum = subprocess.run(
        (
            "sha256sum",
            "--check",
            "--quiet",
            "SHA256SUMS",
        ),
        cwd=fixture.output_directory,
        check=False,
    )
    assert checksum.returncode == 0

    incomplete_root = fixture.output_directory.parent / ".incomplete"
    assert incomplete_root.is_dir()
    assert list(incomplete_root.iterdir()) == []


def test_resume_skips_complete_artifact(
    tmp_path: Path,
) -> None:
    fixture = _create_fixture(tmp_path)
    first = _run_cli(
        fixture,
        "--execute",
    )
    checksum_before = (fixture.output_directory / "SHA256SUMS").read_text(encoding="utf-8")

    second = _run_cli(
        fixture,
        "--execute",
    )

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert "materialization_skipped_complete: true" in second.stdout
    assert "materialization_outcome: skipped" in second.stdout
    assert (fixture.output_directory / "SHA256SUMS").read_text(encoding="utf-8") == checksum_before


def test_materialization_is_byte_reproducible(
    tmp_path: Path,
) -> None:
    fixture = _create_fixture(tmp_path)
    second_output = tmp_path / "second/coverage"

    first = _run_cli(
        fixture,
        "--execute",
    )
    second = _run_cli(
        fixture,
        "--execute",
        output_directory=second_output,
    )

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr

    for filename in (
        "SHA256SUMS",
        "entity-ids.json",
        "matrix.npz",
        "metadata.json",
        "test-ids.json",
    ):
        assert (fixture.output_directory / filename).read_bytes() == (
            second_output / filename
        ).read_bytes()


def test_refuses_corrupted_existing_artifact(
    tmp_path: Path,
) -> None:
    fixture = _create_fixture(tmp_path)
    first = _run_cli(
        fixture,
        "--execute",
    )
    assert first.returncode == 0, first.stderr

    (fixture.output_directory / "metadata.json").write_text(
        "{}\n",
        encoding="utf-8",
    )

    second = _run_cli(
        fixture,
        "--execute",
    )

    assert second.returncode == 1
    assert "incomplete or invalid final coverage artifact" in second.stderr


def test_rejects_incorrect_eligibility_flag(
    tmp_path: Path,
) -> None:
    fixture = _create_fixture(tmp_path)
    gamma_directory = fixture.replay_directory / fixture.output_keys[2]
    result_path = gamma_directory / "result.json"
    result = json.loads(
        result_path.read_text(encoding="utf-8"),
    )
    result["coverage_eligible"] = True
    _write_json(result_path, result)
    _write_checksums(gamma_directory)

    completed = _run_cli(fixture)

    assert completed.returncode == 1
    assert "coverage eligibility flag mismatch" in completed.stderr
    assert not fixture.output_directory.exists()
