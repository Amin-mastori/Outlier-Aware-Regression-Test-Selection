"""Integration-style tests for the RTPTorrent per-test replay planner."""

from __future__ import annotations

import csv
import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPOSITORY_ROOT / "scripts/replay_rtptorrent_per_test_coverage.py"
FIELDS = (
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
ORIGINAL_POM = "<project>\n  <argLine>-Xmx1g -XX:MaxPermSize=256m</argLine>\n</project>\n"
OVERLAY_POM = "<project>\n  <argLine>@{argLine} -Xmx1g -XX:MaxPermSize=256m</argLine>\n</project>\n"


@dataclass(frozen=True, slots=True)
class _Fixture:
    manifest_path: Path
    worktree: Path
    output_directory: Path
    fake_bin: Path
    commit: str


def _run_command(
    command: Sequence[str],
    *,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command),
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )


def _git(
    worktree: Path,
    *arguments: str,
) -> subprocess.CompletedProcess[str]:
    return _run_command(
        ("git", *arguments),
        cwd=worktree,
    )


def _rows() -> list[dict[str, str]]:
    return [
        {
            "index": "0",
            "test_name": "org.example.AlphaTest",
            "source_path": "src/test/java/org/example/AlphaTest.java",
            "recorded_duration_seconds": "1.25",
            "recorded_test_methods": "1",
            "recorded_failures": "0",
            "recorded_errors": "0",
            "recorded_skipped": "0",
            "recorded_failed": "False",
        },
        {
            "index": "1",
            "test_name": "org.example.BetaTest",
            "source_path": "src/test/java/org/example/BetaTest.java",
            "recorded_duration_seconds": "2.5",
            "recorded_test_methods": "2",
            "recorded_failures": "0",
            "recorded_errors": "0",
            "recorded_skipped": "0",
            "recorded_failed": "False",
        },
    ]


def _write_manifest(
    path: Path,
    rows: Sequence[dict[str, str]],
) -> None:
    with path.open(
        mode="w",
        encoding="utf-8",
        newline="",
    ) as manifest_file:
        writer = csv.DictWriter(
            manifest_file,
            fieldnames=FIELDS,
        )
        writer.writeheader()
        writer.writerows(rows)


def _create_fixture(tmp_path: Path) -> _Fixture:
    worktree = tmp_path / "subject"
    worktree.mkdir()
    _git(worktree, "init", "--quiet")
    _git(worktree, "config", "user.name", "Replay Test")
    _git(worktree, "config", "user.email", "replay@example.invalid")

    source_directory = worktree / "src/test/java/org/example"
    source_directory.mkdir(parents=True)
    (source_directory / "AlphaTest.java").write_text(
        "package org.example;\nclass AlphaTest {}\n",
        encoding="utf-8",
    )
    (source_directory / "BetaTest.java").write_text(
        "package org.example;\nclass BetaTest {}\n",
        encoding="utf-8",
    )
    (worktree / "pom.xml").write_text(
        ORIGINAL_POM,
        encoding="utf-8",
    )
    (worktree / "littleproxy_cert").write_text(
        "committed certificate\n",
        encoding="utf-8",
    )
    _git(worktree, "add", ".")
    _git(worktree, "commit", "--quiet", "-m", "fixture")
    commit = _git(worktree, "rev-parse", "HEAD").stdout.strip()

    (worktree / "pom.xml").write_text(
        OVERLAY_POM,
        encoding="utf-8",
    )

    manifest_path = tmp_path / "test-classes.csv"
    _write_manifest(
        manifest_path,
        _rows(),
    )

    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    fake_docker = fake_bin / "docker"
    fake_docker.write_text(
        "#!/bin/sh\nexit 0\n",
        encoding="utf-8",
    )
    fake_docker.chmod(0o755)

    return _Fixture(
        manifest_path=manifest_path,
        worktree=worktree,
        output_directory=tmp_path / "runs",
        fake_bin=fake_bin,
        commit=commit,
    )


def _run_cli(
    fixture: _Fixture,
    *arguments: str,
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PATH"] = str(fixture.fake_bin) + os.pathsep + environment["PATH"]
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--manifest",
            str(fixture.manifest_path),
            "--worktree",
            str(fixture.worktree),
            "--output-directory",
            str(fixture.output_directory),
            "--expected-commit",
            fixture.commit,
            "--replay-image",
            "fake-image@sha256:fixture",
            "--maven-cache-volume",
            "fake-cache",
            *arguments,
        ],
        cwd=REPOSITORY_ROOT,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )


def test_plan_validates_and_selects_contiguous_window(
    tmp_path: Path,
) -> None:
    fixture = _create_fixture(tmp_path)

    completed = _run_cli(
        fixture,
        "--plan",
        "--start-index",
        "1",
        "--limit",
        "1",
    )

    assert completed.returncode == 0
    assert "mode: plan" in completed.stdout
    assert "manifest_cases: 2" in completed.stdout
    assert "selected_cases: 1" in completed.stdout
    assert "plan_case: 1" in completed.stdout
    assert "001-beta" in completed.stdout
    assert "plan_case: 0" not in completed.stdout
    assert "preflight_valid: true" in completed.stdout
    assert completed.stderr == ""
    assert not fixture.output_directory.exists()


def test_refuses_execution_before_it_is_enabled(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)

    completed = _run_cli(fixture)

    assert completed.returncode == 1
    assert "execution is not enabled yet" in completed.stderr
    assert completed.stdout == ""
    assert not fixture.output_directory.exists()


def test_rejects_start_index_outside_manifest(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)

    completed = _run_cli(
        fixture,
        "--plan",
        "--start-index",
        "2",
    )

    assert completed.returncode == 1
    assert "outside a 2-case manifest" in completed.stderr


def test_rejects_unapproved_worktree_changes(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)
    (fixture.worktree / "littleproxy_cert").write_text(
        "mutated certificate\n",
        encoding="utf-8",
    )

    completed = _run_cli(fixture, "--plan")

    assert completed.returncode == 1
    assert "only the approved pom.xml overlay" in completed.stderr


def test_rejects_inexact_pom_overlay(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)
    (fixture.worktree / "pom.xml").write_text(
        OVERLAY_POM.replace("-Xmx1g", "-Xmx2g"),
        encoding="utf-8",
    )

    completed = _run_cli(fixture, "--plan")

    assert completed.returncode == 1
    assert "does not match the exact JaCoCo replay overlay" in completed.stderr


def test_rejects_manifest_source_that_does_not_exist(
    tmp_path: Path,
) -> None:
    fixture = _create_fixture(tmp_path)
    ghost_row = _rows()[0]
    ghost_row["test_name"] = "org.example.GhostTest"
    ghost_row["source_path"] = "src/test/java/org/example/GhostTest.java"
    _write_manifest(
        fixture.manifest_path,
        [ghost_row],
    )

    completed = _run_cli(fixture, "--plan")

    assert completed.returncode == 1
    assert "manifest source file does not exist" in completed.stderr
