"""Plan deterministic per-test JaCoCo replays for RTPTorrent LittleProxy."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from outlier_aware_rts.data import (
    PerTestCoverageCase,
    PerTestCoverageManifest,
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
DEFAULT_REPLAY_ROOT = REPOSITORY_ROOT / "data/interim/rtptorrent/1.1/replays" / DEFAULT_JOB_ID
DEFAULT_MANIFEST_PATH = DEFAULT_REPLAY_ROOT / "per-test-coverage/inputs/test-classes.csv"
DEFAULT_WORKTREE_PATH = REPOSITORY_ROOT / "data/interim/rtptorrent/1.1/worktrees" / DEFAULT_JOB_ID
DEFAULT_OUTPUT_DIRECTORY = DEFAULT_REPLAY_ROOT / "per-test-coverage/runs"
_ORIGINAL_ARGLINE = "<argLine>-Xmx1g -XX:MaxPermSize=256m</argLine>"
_JACOCO_ARGLINE = "<argLine>@{argLine} -Xmx1g -XX:MaxPermSize=256m</argLine>"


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
    """Require the exact JaCoCo-compatible Surefire argLine overlay."""

    committed_pom = _git(
        worktree,
        ("show", "HEAD:pom.xml"),
    ).stdout
    if committed_pom.count(_ORIGINAL_ARGLINE) != 1:
        raise ValueError(
            "committed pom.xml does not contain the expected Surefire argLine",
        )

    expected_pom = committed_pom.replace(
        _ORIGINAL_ARGLINE,
        _JACOCO_ARGLINE,
    )
    observed_pom = (worktree / "pom.xml").read_text(encoding="utf-8")
    if observed_pom != expected_pom:
        raise ValueError("pom.xml does not match the exact JaCoCo replay overlay")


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
    if status_lines != [" M pom.xml"]:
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


def _parse_arguments(
    argv: Sequence[str] | None,
) -> argparse.Namespace:
    """Parse runner preflight and replay-selection arguments."""

    parser = argparse.ArgumentParser(
        description=(
            "Validate and plan deterministic per-test JaCoCo replays "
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
    return parser.parse_args(argv)


def _run(arguments: argparse.Namespace) -> int:
    """Validate replay prerequisites and print the exact ordered plan."""

    manifest_path = cast(Path, arguments.manifest).resolve()
    worktree = cast(Path, arguments.worktree).resolve()
    output_directory = cast(Path, arguments.output_directory).resolve()
    expected_commit = cast(str, arguments.expected_commit)
    replay_image = cast(str, arguments.replay_image)
    maven_cache_volume = cast(str, arguments.maven_cache_volume)

    if not cast(bool, arguments.plan):
        raise ValueError(
            "execution is not enabled yet; pass --plan for the validated preflight",
        )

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

    print("mode: plan")
    print("manifest:", manifest_path)
    print("manifest_cases:", manifest.n_cases)
    print("selected_cases:", len(selected_cases))
    print("worktree:", worktree)
    print("expected_commit:", expected_commit)
    print("output_directory:", output_directory)
    print("job_id:", cast(str, arguments.job_id))
    print("replay_image:", replay_image)
    print("maven_cache_volume:", maven_cache_volume)
    print("jacoco_version:", cast(str, arguments.jacoco_version))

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
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI with concise failures and stable exit codes."""

    try:
        return _run(_parse_arguments(argv))
    except (
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
