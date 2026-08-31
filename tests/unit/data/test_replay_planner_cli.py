"""Integration-style tests for the RTPTorrent per-test replay planner."""

from __future__ import annotations

import csv
import json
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
DEFAULT_JAVA_TOOL_OPTIONS = (
    "-Djdk.tls.client.protocols=TLSv1.2 "
    "-Djdk.tls.server.protocols=TLSv1.2 "
    "-Dhttps.protocols=TLSv1.2"
)
ALTERNATE_JAVA_TOOL_OPTIONS = "-Djdk.tls.client.protocols=TLSv1.1"
FAKE_DOCKER_SCRIPT = """#!/usr/bin/env python3
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

arguments = sys.argv[1:]
if arguments[:2] in (["image", "inspect"], ["volume", "inspect"]):
    raise SystemExit(0)
if not arguments or arguments[0] != "run":
    raise SystemExit(2)

mode = os.environ.get("FAKE_DOCKER_MODE", "success")
if mode == "fail-run":
    raise SystemExit(91)
is_skipped = mode == "skipped"

volumes: dict[str, Path] = {}
for index, argument in enumerate(arguments):
    if argument == "--volume":
        host_path, container_path = arguments[index + 1].rsplit(":", maxsplit=1)
        volumes[container_path] = Path(host_path)

worktree = volumes["/workspace"]
result_directory = volumes["/results"]
test_name = next(
    argument.removeprefix("-Dtest=")
    for argument in arguments
    if argument.startswith("-Dtest=")
)

target_directory = worktree / "target"
shutil.rmtree(target_directory, ignore_errors=True)
surefire_directory = target_directory / "surefire-reports"
jacoco_directory = target_directory / "site/jacoco"
surefire_directory.mkdir(parents=True)
jacoco_directory.mkdir(parents=True)
result_directory.mkdir(parents=True, exist_ok=True)

(result_directory / "jacoco.exec").write_bytes(b"fixture-jacoco-exec")
(worktree / "littleproxy_cert").write_text(
    "mutated by fake replay\\n",
    encoding="utf-8",
)

surefire_xml = (
    '<?xml version="1.0" encoding="UTF-8"?>\\n'
    f'<testsuite name="{test_name}" tests="1" failures="0" '
    'errors="0" skipped="0" time="0.25">\\n'
    f'  <testcase classname="{test_name}" name="fixture" time="0.25"/>\\n'
    "</testsuite>\\n"
)
if is_skipped:
    surefire_xml = (
        surefire_xml.replace('skipped="0"', 'skipped="1"')
        .replace("/>", "><skipped/></testcase>")
    )

(surefire_directory / f"TEST-{test_name}.xml").write_text(
    surefire_xml,
    encoding="utf-8",
)

jacoco_xml = (
    '<?xml version="1.0" encoding="UTF-8"?>\\n'
    '<report name="fixture">\\n'
    '  <sessioninfo id="fixture" start="0" dump="1"/>\\n'
    '  <package name="org/example">\\n'
    '    <class name="org/example/Subject" sourcefilename="Subject.java">\\n'
    '      <method name="fixture" desc="()V" line="1">\\n'
    '        <counter type="INSTRUCTION" missed="0" covered="1"/>\\n'
    '        <counter type="LINE" missed="0" covered="1"/>\\n'
    '        <counter type="COMPLEXITY" missed="0" covered="1"/>\\n'
    '        <counter type="METHOD" missed="0" covered="1"/>\\n'
    "      </method>\\n"
    '      <counter type="INSTRUCTION" missed="0" covered="1"/>\\n'
    '      <counter type="LINE" missed="0" covered="1"/>\\n'
    '      <counter type="COMPLEXITY" missed="0" covered="1"/>\\n'
    '      <counter type="METHOD" missed="0" covered="1"/>\\n'
    '      <counter type="CLASS" missed="0" covered="1"/>\\n'
    "    </class>\\n"
    '    <sourcefile name="Subject.java">\\n'
    '      <line nr="1" mi="0" ci="1" mb="0" cb="0"/>\\n'
    '      <counter type="INSTRUCTION" missed="0" covered="1"/>\\n'
    '      <counter type="LINE" missed="0" covered="1"/>\\n'
    "    </sourcefile>\\n"
    '    <counter type="INSTRUCTION" missed="0" covered="1"/>\\n'
    '    <counter type="LINE" missed="0" covered="1"/>\\n'
    '    <counter type="COMPLEXITY" missed="0" covered="1"/>\\n'
    '    <counter type="METHOD" missed="0" covered="1"/>\\n'
    '    <counter type="CLASS" missed="0" covered="1"/>\\n'
    "  </package>\\n"
    '  <counter type="INSTRUCTION" missed="0" covered="1"/>\\n'
    '  <counter type="LINE" missed="0" covered="1"/>\\n'
    '  <counter type="COMPLEXITY" missed="0" covered="1"/>\\n'
    '  <counter type="METHOD" missed="0" covered="1"/>\\n'
    '  <counter type="CLASS" missed="0" covered="1"/>\\n'
    "</report>\\n"
)
if is_skipped:
    jacoco_xml = jacoco_xml.replace(
        'missed="0" covered="1"',
        'missed="1" covered="0"',
    ).replace(
        'mi="0" ci="1"',
        'mi="1" ci="0"',
    )

(jacoco_directory / "jacoco.xml").write_text(
    jacoco_xml,
    encoding="utf-8",
)

print("fake Maven replay:", test_name)
if mode == "maven-failure":
    raise SystemExit(9)
raise SystemExit(0)
"""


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
    (worktree / ".gitignore").write_text(
        "target/\n",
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
        FAKE_DOCKER_SCRIPT,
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
    fake_mode: str = "success",
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PATH"] = str(fixture.fake_bin) + os.pathsep + environment["PATH"]
    environment["FAKE_DOCKER_MODE"] = fake_mode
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
    assert f"java_tool_options: {DEFAULT_JAVA_TOOL_OPTIONS}" in completed.stdout
    assert completed.stderr == ""
    assert not fixture.output_directory.exists()


def test_execute_publishes_validated_atomic_evidence(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)

    completed = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
    )

    result_directory = fixture.output_directory / "000-alpha"
    result = json.loads(
        (result_directory / "result.json").read_text(encoding="utf-8"),
    )

    assert completed.returncode == 0
    assert "mode: execute" in completed.stdout
    assert "replay_completed: 000-alpha" in completed.stdout
    assert "replay_completed_cases: 1" in completed.stdout
    assert "replay_skipped_cases: 0" in completed.stdout
    assert "execution_complete: true" in completed.stdout
    assert completed.stderr == ""
    assert result["schema_version"] == 3
    assert result["status"] == "complete"
    assert result["java_tool_options"] == DEFAULT_JAVA_TOOL_OPTIONS
    assert result["manifest_case"]["test_name"] == "org.example.AlphaTest"
    assert result["surefire"]["tests"] == 1
    assert result["coverage"]["n_tests"] == 1
    assert result["coverage"]["covered_entities"] == 1
    assert result["outcome_matches_manifest"] is True
    assert result["coverage_eligible"] is True
    assert result["certificate_mutated_and_restored"] is True
    assert "replay_outcome_matches_manifest: 000-alpha true" in completed.stdout
    assert "replay_coverage_eligible: 000-alpha true" in completed.stdout

    java_options_argument = f"JAVA_TOOL_OPTIONS={DEFAULT_JAVA_TOOL_OPTIONS}"
    java_options_index = result["docker_command"].index(java_options_argument)
    assert result["docker_command"][java_options_index - 1] == "--env"

    assert (fixture.worktree / "littleproxy_cert").read_text(
        encoding="utf-8"
    ) == "committed certificate\n"
    assert (result_directory / "littleproxy_cert.after-test").read_text(
        encoding="utf-8"
    ) == "mutated by fake replay\n"

    checksum_lines = (result_directory / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert checksum_lines
    for checksum_line in checksum_lines:
        _, relative_name = checksum_line.split("  ", maxsplit=1)
        assert not Path(relative_name).is_absolute()

    incomplete_root = fixture.output_directory / ".incomplete"
    assert incomplete_root.is_dir()
    assert not tuple(incomplete_root.iterdir())


def test_execute_resumes_by_skipping_complete_evidence(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)
    first = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
    )
    assert first.returncode == 0

    resumed = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
        fake_mode="fail-run",
    )

    assert resumed.returncode == 0
    assert "replay_skipped_complete: 000-alpha" in resumed.stdout
    assert "replay_completed_cases: 0" in resumed.stdout
    assert "replay_skipped_cases: 1" in resumed.stdout
    assert "execution_complete: true" in resumed.stdout
    assert resumed.stderr == ""


def test_resume_rejects_changed_java_tool_options(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)
    first = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
    )
    assert first.returncode == 0

    result_path = fixture.output_directory / "000-alpha/result.json"
    original_result = result_path.read_text(encoding="utf-8")

    resumed = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
        f"--java-tool-options={ALTERNATE_JAVA_TOOL_OPTIONS}",
        fake_mode="fail-run",
    )

    assert resumed.returncode == 1
    assert "incomplete or invalid final replay directory exists" in resumed.stderr
    assert "replay_skipped_complete" not in resumed.stdout
    assert "Traceback" not in resumed.stderr
    assert result_path.read_text(encoding="utf-8") == original_result


def test_execute_marks_outcome_mismatch_ineligible(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)
    _write_manifest(
        fixture.manifest_path,
        [
            {
                "index": "0",
                "test_name": "org.example.AlphaTest",
                "source_path": ("src/test/java/org/example/AlphaTest.java"),
                "recorded_duration_seconds": "0.25",
                "recorded_test_methods": "1",
                "recorded_failures": "1",
                "recorded_errors": "0",
                "recorded_skipped": "0",
                "recorded_failed": "True",
            },
        ],
    )

    completed = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
    )

    assert completed.returncode == 0, completed.stderr

    result_path = fixture.output_directory / "000-alpha/result.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))

    assert result["status"] == "complete"
    assert result["manifest_case"]["recorded_failures"] == 1
    assert result["manifest_case"]["recorded_failed"] is True
    assert result["surefire"]["failures"] == 0
    assert result["surefire"]["failed"] is False
    assert result["outcome_matches_manifest"] is False
    assert result["coverage_eligible"] is False
    assert "replay_outcome_matches_manifest: 000-alpha false" in completed.stdout
    assert "replay_coverage_eligible: 000-alpha false" in completed.stdout
    assert completed.stderr == ""


def test_execute_marks_zero_coverage_ineligible(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)
    _write_manifest(
        fixture.manifest_path,
        [
            {
                "index": "0",
                "test_name": "org.example.AlphaTest",
                "source_path": ("src/test/java/org/example/AlphaTest.java"),
                "recorded_duration_seconds": "0.25",
                "recorded_test_methods": "1",
                "recorded_failures": "0",
                "recorded_errors": "0",
                "recorded_skipped": "1",
                "recorded_failed": "False",
            },
        ],
    )

    completed = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
        fake_mode="skipped",
    )

    assert completed.returncode == 0, completed.stderr

    result_path = fixture.output_directory / "000-alpha/result.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))

    assert result["schema_version"] == 3
    assert result["status"] == "complete"
    assert result["surefire"]["tests"] == 1
    assert result["surefire"]["skipped"] == 1
    assert result["surefire"]["failed"] is False
    assert result["coverage"]["n_tests"] == 1
    assert result["coverage"]["n_entities"] == 1
    assert result["coverage"]["covered_entities"] == 0
    assert result["coverage"]["jacoco_exec_bytes"] > 0
    assert result["outcome_matches_manifest"] is True
    assert result["coverage_eligible"] is False
    assert "replay_outcome_matches_manifest: 000-alpha true" in completed.stdout
    assert "replay_coverage_eligible: 000-alpha false" in completed.stdout
    assert completed.stderr == ""


def test_execute_refuses_corrupted_final_evidence(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)
    first = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
    )
    assert first.returncode == 0

    maven_log = fixture.output_directory / "000-alpha/maven.log"
    maven_log.write_text(
        "tampered evidence\n",
        encoding="utf-8",
    )

    completed = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
        fake_mode="fail-run",
    )

    assert completed.returncode == 1
    assert "incomplete or invalid final replay directory exists" in completed.stderr
    assert "Traceback" not in completed.stderr
    assert maven_log.read_text(encoding="utf-8") == "tampered evidence\n"


def test_execute_retains_failed_evidence_and_restores_certificate(
    tmp_path: Path,
) -> None:
    fixture = _create_fixture(tmp_path)

    completed = _run_cli(
        fixture,
        "--execute",
        "--limit",
        "1",
        fake_mode="maven-failure",
    )

    assert completed.returncode == 1
    assert "replay failed; incomplete evidence retained" in completed.stderr
    assert "Traceback" not in completed.stderr
    assert not (fixture.output_directory / "000-alpha").exists()

    incomplete_directories = tuple(
        (fixture.output_directory / ".incomplete").iterdir(),
    )
    assert len(incomplete_directories) == 1
    assert "exited with code 9" in (incomplete_directories[0] / "FAILED").read_text(
        encoding="utf-8"
    )
    assert (fixture.worktree / "littleproxy_cert").read_text(
        encoding="utf-8"
    ) == "committed certificate\n"
    assert (incomplete_directories[0] / "littleproxy_cert.after-test").read_text(
        encoding="utf-8"
    ) == "mutated by fake replay\n"


def test_rejects_plan_and_execute_together(tmp_path: Path) -> None:
    fixture = _create_fixture(tmp_path)

    completed = _run_cli(
        fixture,
        "--plan",
        "--execute",
    )

    assert completed.returncode == 1
    assert "--plan and --execute are mutually exclusive" in completed.stderr
    assert completed.stdout == ""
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
