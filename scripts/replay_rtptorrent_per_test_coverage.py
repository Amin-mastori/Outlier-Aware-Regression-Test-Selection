"""Plan and execute deterministic per-test JaCoCo replays for RTPTorrent."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from outlier_aware_rts.data import (
    PerTestCoverageCase,
    PerTestCoverageManifest,
    build_jacoco_line_coverage_matrix,
    load_per_test_coverage_manifest,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_JOB_ID = "job-133623203"
DEFAULT_EXPECTED_COMMIT = "6d8cdcd7a32c9a7ed51c13140201fbe9018d9aa9"
DEFAULT_REPLAY_IMAGE = (
    "maven@sha256:15522857a08bc468b05f4284d4a5a6c49eff7af7abfe16dc7770609484a67b8b"
)
DEFAULT_MAVEN_CACHE_VOLUME = "dbscan-rts-rtptorrent-maven-cache"
DEFAULT_JACOCO_VERSION = "0.8.12"
REPLAY_RESULT_SCHEMA_VERSION = 3
DEFAULT_JAVA_TOOL_OPTIONS = (
    "-Djdk.tls.client.protocols=TLSv1.2 "
    "-Djdk.tls.server.protocols=TLSv1.2 "
    "-Dhttps.protocols=TLSv1.2"
)
DEFAULT_REPLAY_ROOT = REPOSITORY_ROOT / "data/interim/rtptorrent/1.1/replays" / DEFAULT_JOB_ID
DEFAULT_MANIFEST_PATH = DEFAULT_REPLAY_ROOT / "per-test-coverage/inputs/test-classes.csv"
DEFAULT_WORKTREE_PATH = REPOSITORY_ROOT / "data/interim/rtptorrent/1.1/worktrees" / DEFAULT_JOB_ID
DEFAULT_OUTPUT_DIRECTORY = DEFAULT_REPLAY_ROOT / "per-test-coverage/runs-v3-tls12"
_ORIGINAL_ARGLINE = "<argLine>-Xmx1g -XX:MaxPermSize=256m</argLine>"
_JACOCO_ARGLINE = "<argLine>@{argLine} -Xmx1g -XX:MaxPermSize=256m</argLine>"
_PGINSTRUMENT_ARGLINE = (
    "<argLine>-javaagent:pginstrument-0.1.0-shadow.jar "
    "-Xbootclasspath/a:pginstrument-0.1.0-shadow.jar "
    "-Dpginstrument.outfile=LittleProxy.pro</argLine>"
)


def _non_negative_integer(value: str) -> int:
    """Parse one non-negative command-line integer."""

    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("value must be a non-negative integer")
    return parsed


def _positive_integer(value: str) -> int:
    """Parse one strictly positive command-line integer."""

    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be a positive integer")
    return parsed


def _non_empty_text(value: str) -> str:
    """Normalize and require one non-empty command-line string."""

    normalized = value.strip()
    if not normalized:
        raise argparse.ArgumentTypeError(
            "value must contain non-whitespace characters",
        )
    return normalized


def _run_text(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run one shell-free command and capture deterministic text output."""

    return subprocess.run(
        list(command),
        cwd=cwd,
        check=check,
        capture_output=True,
        text=True,
    )


def _git(
    worktree: Path,
    arguments: Sequence[str],
    *,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run Git against the detached subject checkout."""

    return _run_text(
        (
            "git",
            "-C",
            str(worktree),
            *arguments,
        ),
        check=check,
    )


def _validate_pom_overlay(worktree: Path) -> None:
    """Validate the exact compatibility overlay or a clean POM without an argLine."""

    committed_pom = _git(worktree, ("show", "HEAD:pom.xml")).stdout
    if committed_pom.count(_ORIGINAL_ARGLINE) == 1:
        expected_pom = committed_pom.replace(_ORIGINAL_ARGLINE, _JACOCO_ARGLINE)
        mismatch = "pom.xml does not match the exact JaCoCo replay overlay"
    elif committed_pom.count(_PGINSTRUMENT_ARGLINE) == 1:
        # Removing the legacy override lets JaCoCo supply the Surefire argLine.
        expected_pom = committed_pom.replace(_PGINSTRUMENT_ARGLINE, "")
        mismatch = "pom.xml does not match the exact JaCoCo replay overlay"
    elif "<argLine" not in committed_pom:
        # JaCoCo supplies the Maven argLine property when Surefire has no override.
        expected_pom = committed_pom
        mismatch = "pom.xml does not match the approved JaCoCo replay configuration"
    else:
        raise ValueError("committed pom.xml has an unsupported Surefire argLine")
    observed_pom = (worktree / "pom.xml").read_text(encoding="utf-8")
    if observed_pom != expected_pom:
        raise ValueError(mismatch)


def _validate_worktree(
    worktree: Path,
    manifest: PerTestCoverageManifest,
    *,
    expected_commit: str,
) -> None:
    """Validate subject identity, overlay, sources, and mutable certificate."""

    if not worktree.is_dir():
        raise ValueError(f"worktree does not exist: {worktree}")

    observed_commit = _git(
        worktree,
        ("rev-parse", "HEAD"),
    ).stdout.strip()
    if observed_commit != expected_commit:
        raise ValueError(
            f"worktree commit mismatch: expected {expected_commit}, observed {observed_commit}",
        )

    status_lines = _git(
        worktree,
        (
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
        ),
    ).stdout.splitlines()
    if status_lines not in ([], [" M pom.xml"]):
        raise ValueError(
            "worktree must contain only the approved pom.xml overlay; "
            f"observed status: {status_lines!r}",
        )

    _validate_pom_overlay(worktree)

    certificate_status = _git(
        worktree,
        (
            "diff",
            "--quiet",
            "--",
            "littleproxy_cert",
        ),
        check=False,
    )
    if certificate_status.returncode != 0:
        raise ValueError("littleproxy_cert does not match the subject commit")

    for case in manifest.cases:
        source_path = worktree / Path(case.source_path)
        if not source_path.is_file():
            raise ValueError(
                f"manifest source file does not exist: {case.source_path}",
            )


def _validate_docker_environment(
    *,
    replay_image: str,
    maven_cache_volume: str,
) -> None:
    """Require the pinned image and named Maven cache to exist locally."""

    _run_text(
        (
            "docker",
            "image",
            "inspect",
            replay_image,
        ),
    )
    _run_text(
        (
            "docker",
            "volume",
            "inspect",
            maven_cache_volume,
        ),
    )


def _select_cases(
    manifest: PerTestCoverageManifest,
    *,
    start_index: int,
    limit: int | None,
) -> tuple[PerTestCoverageCase, ...]:
    """Select one ordered contiguous replay window."""

    if start_index >= manifest.n_cases:
        raise ValueError(
            f"start index {start_index} is outside a {manifest.n_cases}-case manifest",
        )

    stop_index = manifest.n_cases
    if limit is not None:
        stop_index = min(
            start_index + limit,
            manifest.n_cases,
        )
    return manifest.cases[start_index:stop_index]


def _case_metadata(case: PerTestCoverageCase) -> dict[str, object]:
    """Serialize one validated manifest case for replay provenance."""

    return {
        "index": case.index,
        "test_name": case.test_name,
        "source_path": case.source_path.as_posix(),
        "recorded_duration_seconds": case.recorded_duration_seconds,
        "recorded_test_methods": case.recorded_test_methods,
        "recorded_failures": case.recorded_failures,
        "recorded_errors": case.recorded_errors,
        "recorded_skipped": case.recorded_skipped,
        "recorded_failed": case.recorded_failed,
        "output_key": case.output_key,
    }


def _sha256(path: Path) -> str:
    """Calculate a file SHA-256 digest in bounded chunks."""

    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_files(directory: Path) -> tuple[Path, ...]:
    """Return deterministic artifact files excluding the checksum manifest."""

    return tuple(
        sorted(
            (path for path in directory.rglob("*") if path.is_file() and path.name != "SHA256SUMS"),
            key=lambda path: path.relative_to(directory).as_posix(),
        ),
    )


def _write_checksums(directory: Path) -> None:
    """Write portable relative SHA-256 evidence for every replay artifact."""

    lines = [
        f"{_sha256(path)}  {path.relative_to(directory).as_posix()}"
        for path in _artifact_files(directory)
    ]
    (directory / "SHA256SUMS").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


def _verify_checksums(directory: Path) -> bool:
    """Verify the exact relative file set and all recorded SHA-256 values."""

    checksum_path = directory / "SHA256SUMS"
    if not checksum_path.is_file():
        return False

    recorded: dict[str, str] = {}
    for line in checksum_path.read_text(encoding="utf-8").splitlines():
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

    observed_files = {
        path.relative_to(directory).as_posix(): path for path in _artifact_files(directory)
    }
    if set(recorded) != set(observed_files):
        return False

    return all(
        _sha256(observed_files[relative_name]) == digest
        for relative_name, digest in recorded.items()
    )


def _outcome_matches_manifest(
    case: PerTestCoverageCase,
    surefire: dict[str, object],
) -> bool:
    """Return whether observed Surefire outcomes reproduce the manifest."""

    return (
        surefire.get("tests") == case.recorded_test_methods
        and surefire.get("failures") == case.recorded_failures
        and surefire.get("errors") == case.recorded_errors
        and surefire.get("skipped") == case.recorded_skipped
        and surefire.get("failed") == case.recorded_failed
    )


def _coverage_is_eligible(
    *,
    outcome_matches_manifest: bool,
    coverage: dict[str, object],
) -> bool:
    """Require outcome reproduction and at least one covered entity."""

    covered_entities = coverage.get("covered_entities")
    return (
        outcome_matches_manifest
        and isinstance(covered_entities, int)
        and not isinstance(covered_entities, bool)
        and covered_entities > 0
    )


def _is_complete(
    directory: Path,
    case: PerTestCoverageCase,
    *,
    expected_commit: str,
    job_id: str,
    replay_image: str,
    maven_cache_volume: str,
    jacoco_version: str,
    java_tool_options: str,
) -> bool:
    """Recognize a complete, configuration-matching replay for resume."""

    result_path = directory / "result.json"
    if not result_path.is_file():
        return False

    try:
        loaded: object = json.loads(
            result_path.read_text(encoding="utf-8"),
        )
    except json.JSONDecodeError:
        return False

    if not isinstance(loaded, dict):
        return False

    expected_values: dict[str, object] = {
        "schema_version": REPLAY_RESULT_SCHEMA_VERSION,
        "status": "complete",
        "subject_commit": expected_commit,
        "job_id": job_id,
        "replay_image": replay_image,
        "maven_cache_volume": maven_cache_volume,
        "jacoco_version": jacoco_version,
        "java_tool_options": java_tool_options,
        "manifest_case": _case_metadata(case),
    }
    if any(
        loaded.get(field_name) != expected_value
        for field_name, expected_value in expected_values.items()
    ):
        return False

    surefire = loaded.get("surefire")
    if not isinstance(surefire, dict):
        return False

    coverage = loaded.get("coverage")
    if not isinstance(coverage, dict):
        return False

    outcome_matches_manifest = _outcome_matches_manifest(
        case,
        surefire,
    )
    if loaded.get("outcome_matches_manifest") != outcome_matches_manifest:
        return False

    coverage_eligible = _coverage_is_eligible(
        outcome_matches_manifest=outcome_matches_manifest,
        coverage=coverage,
    )
    if loaded.get("coverage_eligible") != coverage_eligible:
        return False

    required_paths = (
        directory / "maven.log",
        directory / "jacoco.exec",
        directory / "jacoco-report/jacoco.xml",
        directory / "surefire-reports",
    )
    if not all(path.exists() for path in required_paths):
        return False

    return _verify_checksums(directory)


def _docker_command(
    case: PerTestCoverageCase,
    *,
    worktree: Path,
    result_directory: Path,
    job_id: str,
    replay_image: str,
    maven_cache_volume: str,
    jacoco_version: str,
    java_tool_options: str,
) -> tuple[str, ...]:
    """Build the exact shell-free Docker and Maven replay command."""

    return (
        "docker",
        "run",
        "--rm",
        "--platform",
        "linux/amd64",
        "--env",
        "TZ=UTC",
        "--env",
        "LANG=C.UTF-8",
        "--env",
        "LC_ALL=C.UTF-8",
        "--env",
        f"JAVA_TOOL_OPTIONS={java_tool_options}",
        "--volume",
        f"{worktree}:/workspace",
        "--volume",
        f"{result_directory}:/results",
        "--volume",
        f"{maven_cache_volume}:/root/.m2",
        "--workdir",
        "/workspace",
        replay_image,
        "mvn",
        "--batch-mode",
        "--show-version",
        "--no-transfer-progress",
        "-Dstyle.color=never",
        f"-Dtest={case.test_name}",
        "-Dmaven.test.failure.ignore=true",
        "-Djacoco.destFile=/results/jacoco.exec",
        "-Djacoco.dataFile=/results/jacoco.exec",
        "-Djacoco.append=false",
        f"-Djacoco.sessionId={job_id}-test-{case.index:03d}",
        "clean",
        f"org.jacoco:jacoco-maven-plugin:{jacoco_version}:prepare-agent",
        "test",
        f"org.jacoco:jacoco-maven-plugin:{jacoco_version}:report",
    )


def _capture_and_restore_certificate(
    worktree: Path,
    result_directory: Path,
) -> bool:
    """Capture a mutated certificate and restore its committed bytes."""

    certificate_status = _git(
        worktree,
        (
            "diff",
            "--quiet",
            "--",
            "littleproxy_cert",
        ),
        check=False,
    )
    if certificate_status.returncode == 0:
        return False
    if certificate_status.returncode != 1:
        raise RuntimeError("could not inspect littleproxy_cert state")

    certificate_path = worktree / "littleproxy_cert"
    if certificate_path.is_file():
        shutil.copy2(
            certificate_path,
            result_directory / "littleproxy_cert.after-test",
        )

    _git(
        worktree,
        (
            "restore",
            "--source=HEAD",
            "--worktree",
            "--",
            "littleproxy_cert",
        ),
    )
    return True


def _copy_generated_reports(
    worktree: Path,
    result_directory: Path,
) -> None:
    """Copy Maven-generated Surefire and JaCoCo reports into evidence."""

    surefire_source = worktree / "target/surefire-reports"
    jacoco_source = worktree / "target/site/jacoco"
    if not surefire_source.is_dir():
        raise RuntimeError("Maven produced no Surefire report directory")
    if not jacoco_source.is_dir():
        raise RuntimeError("Maven produced no JaCoCo report directory")

    shutil.copytree(
        surefire_source,
        result_directory / "surefire-reports",
    )
    shutil.copytree(
        jacoco_source,
        result_directory / "jacoco-report",
    )


def _summarize_surefire(
    report_directory: Path,
    *,
    expected_test_name: str,
) -> dict[str, object]:
    """Validate Surefire suite identity and aggregate observed outcomes."""

    report_paths = tuple(sorted(report_directory.glob("TEST-*.xml")))
    if not report_paths:
        raise ValueError("replay contains no Surefire XML reports")

    suite_names: list[str] = []
    tests = 0
    failures = 0
    errors = 0
    skipped = 0
    duration_seconds = 0.0

    for report_path in report_paths:
        root = ET.parse(report_path).getroot()
        if root.tag != "testsuite":
            raise ValueError("Surefire XML root must be 'testsuite'")

        suite_name = root.attrib.get("name", "").strip()
        if not suite_name:
            raise ValueError("Surefire testsuite name must not be empty")
        suite_names.append(suite_name)

        tests += int(root.attrib.get("tests", "0"))
        failures += int(root.attrib.get("failures", "0"))
        errors += int(root.attrib.get("errors", "0"))
        skipped += int(root.attrib.get("skipped", "0"))
        duration_seconds += float(root.attrib.get("time", "0"))

    if set(suite_names) != {expected_test_name}:
        raise ValueError(
            "Surefire reports do not belong exclusively to the requested test class",
        )
    if tests <= 0:
        raise ValueError("Surefire reports contain no executed test methods")
    if failures + errors + skipped > tests:
        raise ValueError("Surefire outcome counts exceed executed test methods")
    if not math.isfinite(duration_seconds) or duration_seconds < 0:
        raise ValueError("Surefire duration must be finite and non-negative")

    return {
        "report_count": len(report_paths),
        "suite_names": suite_names,
        "tests": tests,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "failed": failures > 0 or errors > 0,
        "duration_seconds": duration_seconds,
    }


def _summarize_coverage(
    result_directory: Path,
    case: PerTestCoverageCase,
) -> dict[str, object]:
    """Validate JaCoCo evidence through the canonical matrix builder."""

    execution_data_path = result_directory / "jacoco.exec"
    report_path = result_directory / "jacoco-report/jacoco.xml"
    if not execution_data_path.is_file() or execution_data_path.stat().st_size <= 0:
        raise ValueError("replay contains no non-empty jacoco.exec")
    if not report_path.is_file():
        raise ValueError("replay contains no jacoco.xml")

    coverage = build_jacoco_line_coverage_matrix(
        test_ids=(case.test_name,),
        report_paths=(report_path,),
    )
    return {
        "n_tests": coverage.n_tests,
        "n_entities": coverage.n_entities,
        "covered_entities": int(coverage.matrix.nnz),
        "matrix_dtype": str(coverage.matrix.dtype),
        "jacoco_exec_bytes": execution_data_path.stat().st_size,
    }


def _write_json(
    path: Path,
    value: dict[str, object],
) -> None:
    """Write stable human-readable UTF-8 JSON."""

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


def _execute_case(
    case: PerTestCoverageCase,
    manifest: PerTestCoverageManifest,
    *,
    worktree: Path,
    output_directory: Path,
    expected_commit: str,
    job_id: str,
    replay_image: str,
    maven_cache_volume: str,
    jacoco_version: str,
    java_tool_options: str,
) -> str:
    """Execute, validate, and atomically publish one test-class replay."""

    final_directory = output_directory / case.output_key
    if final_directory.exists():
        if _is_complete(
            final_directory,
            case,
            expected_commit=expected_commit,
            job_id=job_id,
            replay_image=replay_image,
            maven_cache_volume=maven_cache_volume,
            jacoco_version=jacoco_version,
            java_tool_options=java_tool_options,
        ):
            print("replay_skipped_complete:", case.output_key, flush=True)
            return "skipped"
        raise ValueError(
            f"incomplete or invalid final replay directory exists: {final_directory}",
        )

    incomplete_root = output_directory / ".incomplete"
    incomplete_root.mkdir(
        parents=True,
        exist_ok=True,
    )
    result_directory = Path(
        tempfile.mkdtemp(
            prefix=f"{case.output_key}.",
            dir=incomplete_root,
        ),
    )
    command = _docker_command(
        case,
        worktree=worktree,
        result_directory=result_directory,
        job_id=job_id,
        replay_image=replay_image,
        maven_cache_volume=maven_cache_volume,
        jacoco_version=jacoco_version,
        java_tool_options=java_tool_options,
    )
    started_at = datetime.now(UTC)
    started_monotonic = time.perf_counter()

    try:
        certificate_changed = False
        try:
            with (result_directory / "maven.log").open("wb") as log_file:
                completed = subprocess.run(
                    command,
                    check=False,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                )
            _copy_generated_reports(
                worktree,
                result_directory,
            )
        finally:
            certificate_changed = _capture_and_restore_certificate(
                worktree,
                result_directory,
            )

        if completed.returncode != 0:
            raise RuntimeError(
                f"Docker Maven replay exited with code {completed.returncode}",
            )

        surefire = _summarize_surefire(
            result_directory / "surefire-reports",
            expected_test_name=case.test_name,
        )
        coverage = _summarize_coverage(
            result_directory,
            case,
        )
        _validate_worktree(
            worktree,
            manifest,
            expected_commit=expected_commit,
        )
        outcome_matches_manifest = _outcome_matches_manifest(
            case,
            surefire,
        )
        coverage_eligible = _coverage_is_eligible(
            outcome_matches_manifest=outcome_matches_manifest,
            coverage=coverage,
        )

        finished_at = datetime.now(UTC)
        result = {
            "schema_version": REPLAY_RESULT_SCHEMA_VERSION,
            "status": "complete",
            "subject_commit": expected_commit,
            "job_id": job_id,
            "replay_image": replay_image,
            "maven_cache_volume": maven_cache_volume,
            "jacoco_version": jacoco_version,
            "java_tool_options": java_tool_options,
            "manifest_case": _case_metadata(case),
            "docker_command": list(command),
            "maven_exit_code": completed.returncode,
            "outcome_matches_manifest": outcome_matches_manifest,
            "coverage_eligible": coverage_eligible,
            "certificate_mutated_and_restored": certificate_changed,
            "started_at_utc": started_at.isoformat(),
            "finished_at_utc": finished_at.isoformat(),
            "wall_duration_seconds": time.perf_counter() - started_monotonic,
            "surefire": surefire,
            "coverage": coverage,
        }
        _write_json(
            result_directory / "result.json",
            result,
        )
        _write_checksums(result_directory)
        result_directory.rename(final_directory)
    except Exception as error:
        (result_directory / "FAILED").write_text(
            f"{type(error).__name__}: {error}\n",
            encoding="utf-8",
        )
        raise RuntimeError(
            f"replay failed; incomplete evidence retained at {result_directory}",
        ) from error

    print(
        "replay_outcome_matches_manifest:",
        case.output_key,
        str(outcome_matches_manifest).lower(),
        flush=True,
    )
    print(
        "replay_coverage_eligible:",
        case.output_key,
        str(coverage_eligible).lower(),
        flush=True,
    )
    print("replay_completed:", case.output_key, flush=True)
    return "completed"


def _parse_arguments(
    argv: Sequence[str] | None,
) -> argparse.Namespace:
    """Parse runner preflight and replay-selection arguments."""

    parser = argparse.ArgumentParser(
        description=(
            "Validate, plan, or execute deterministic per-test JaCoCo replays "
            "for the RTPTorrent LittleProxy subject."
        ),
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST_PATH,
    )
    parser.add_argument(
        "--worktree",
        type=Path,
        default=DEFAULT_WORKTREE_PATH,
    )
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=DEFAULT_OUTPUT_DIRECTORY,
    )
    parser.add_argument(
        "--expected-commit",
        default=DEFAULT_EXPECTED_COMMIT,
    )
    parser.add_argument(
        "--job-id",
        default=DEFAULT_JOB_ID,
    )
    parser.add_argument(
        "--replay-image",
        default=DEFAULT_REPLAY_IMAGE,
    )
    parser.add_argument(
        "--maven-cache-volume",
        default=DEFAULT_MAVEN_CACHE_VOLUME,
    )
    parser.add_argument(
        "--jacoco-version",
        default=DEFAULT_JACOCO_VERSION,
    )
    parser.add_argument(
        "--java-tool-options",
        type=_non_empty_text,
        default=DEFAULT_JAVA_TOOL_OPTIONS,
        help=(
            "Pinned compatibility options applied to every Java process "
            "inside the replay container."
        ),
    )
    parser.add_argument(
        "--start-index",
        type=_non_negative_integer,
        default=0,
    )
    parser.add_argument(
        "--limit",
        type=_positive_integer,
    )
    parser.add_argument(
        "--plan",
        action="store_true",
        help="Validate all inputs and print the replay plan without executing Docker.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute, validate, and atomically publish the selected replays.",
    )
    return parser.parse_args(argv)


def _run(arguments: argparse.Namespace) -> int:
    """Validate prerequisites and plan or execute the selected replays."""

    manifest_path = cast(Path, arguments.manifest).resolve()
    worktree = cast(Path, arguments.worktree).resolve()
    output_directory = cast(Path, arguments.output_directory).resolve()
    expected_commit = cast(str, arguments.expected_commit)
    job_id = cast(str, arguments.job_id)
    replay_image = cast(str, arguments.replay_image)
    maven_cache_volume = cast(str, arguments.maven_cache_volume)
    jacoco_version = cast(str, arguments.jacoco_version)
    java_tool_options = cast(str, arguments.java_tool_options)
    plan = cast(bool, arguments.plan)
    execute = cast(bool, arguments.execute)

    if not plan and not execute:
        raise ValueError(
            "execution is not enabled yet; pass --plan or --execute",
        )
    if plan and execute:
        raise ValueError("--plan and --execute are mutually exclusive")

    manifest = load_per_test_coverage_manifest(manifest_path)
    selected_cases = _select_cases(
        manifest,
        start_index=cast(int, arguments.start_index),
        limit=cast(int | None, arguments.limit),
    )
    _validate_worktree(
        worktree,
        manifest,
        expected_commit=expected_commit,
    )
    _validate_docker_environment(
        replay_image=replay_image,
        maven_cache_volume=maven_cache_volume,
    )

    print("mode:", "execute" if execute else "plan")
    print("manifest:", manifest_path)
    print("manifest_cases:", manifest.n_cases)
    print("selected_cases:", len(selected_cases))
    print("worktree:", worktree)
    print("expected_commit:", expected_commit)
    print("output_directory:", output_directory)
    print("job_id:", job_id)
    print("replay_image:", replay_image)
    print("maven_cache_volume:", maven_cache_volume)
    print("jacoco_version:", jacoco_version)
    print("java_tool_options:", java_tool_options)

    for case in selected_cases:
        print(
            "plan_case:",
            case.index,
            "| output_key:",
            case.output_key,
            "| test_name:",
            case.test_name,
            "| recorded_seconds:",
            case.recorded_duration_seconds,
            "| recorded_failed:",
            str(case.recorded_failed).lower(),
        )

    print("preflight_valid: true")

    if plan:
        return 0

    completed_cases = 0
    skipped_cases = 0
    for case in selected_cases:
        outcome = _execute_case(
            case,
            manifest,
            worktree=worktree,
            output_directory=output_directory,
            expected_commit=expected_commit,
            job_id=job_id,
            replay_image=replay_image,
            maven_cache_volume=maven_cache_volume,
            jacoco_version=jacoco_version,
            java_tool_options=java_tool_options,
        )
        if outcome == "completed":
            completed_cases += 1
        else:
            skipped_cases += 1

    print("replay_completed_cases:", completed_cases)
    print("replay_skipped_cases:", skipped_cases)
    print("execution_complete: true")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI with concise failures and stable exit codes."""

    try:
        return _run(_parse_arguments(argv))
    except (
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
