"""Collect paired Defects4J Cli verdicts, timing samples, and fixed coverage."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

REPOSITORY = Path(__file__).resolve().parents[1]
DEFAULT_COHORT = REPOSITORY / "experiments/defects4j-cli-pilot/cohort.json"
DEFAULT_OUTPUT = REPOSITORY / "data/interim/defects4j/cli-pilot-v1"
TIMEZONE = "America/Los_Angeles"
TEST_LINE = re.compile(r"([^()\s]+)\(([^()\s]+)\)")


@dataclass(frozen=True)
class TestRun:
    executed: frozenset[str]
    failed: frozenset[str]
    wall_seconds: float


def _command(
    command: list[str],
    cwd: Path,
    log: Path,
    *,
    environment: dict[str, str] | None = None,
) -> tuple[str, float]:
    start = perf_counter()
    result = subprocess.run(
        command,
        cwd=cwd,
        env={**os.environ, "TZ": TIMEZONE, **(environment or {})},
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )
    elapsed = round(perf_counter() - start, 6)
    log.write_text(result.stdout + "\n" + result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"{command[0]} {command[1]} exited {result.returncode}. See {log}")
    return result.stdout.strip(), elapsed


def _read_tests(path: Path) -> frozenset[str]:
    tests = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            match = TEST_LINE.fullmatch(line.strip())
            if match is None:
                raise ValueError(f"Unrecognized test entry in {path}: {line}")
            method, test_class = match.groups()
            tests.add(f"{test_class}::{method}")
    return frozenset(tests)


def _test(
    d4j: str,
    checkout: Path,
    logs: Path,
    label: str,
    method: str | None = None,
) -> TestRun:
    for name in ("all_tests", "failing_tests"):
        (checkout / name).unlink(missing_ok=True)
    command = [d4j, "test"]
    if method is not None:
        command.extend(["-t", method])
    _, elapsed = _command(command, checkout, logs / f"{label}.log")
    for name in ("all_tests", "failing_tests"):
        shutil.copyfile(checkout / name, logs / f"{label}-{name}.txt")

    executed = _read_tests(checkout / "all_tests")
    failed = frozenset(
        line.removeprefix("--- ")
        for line in (checkout / "failing_tests").read_text(encoding="utf-8").splitlines()
        if line.startswith("--- ")
    )
    if not executed or not failed <= executed:
        raise ValueError(f"Inconsistent test inventory for {label}.")
    if method is not None and executed != {method}:
        raise ValueError(f"{label} did not execute exactly {method}.")
    return TestRun(executed, failed, elapsed)


def _coverage(d4j: str, fixed: Path, logs: Path, label: str, method: str) -> dict[str, object]:
    xml = fixed / "coverage.xml"
    xml.unlink(missing_ok=True)
    _command(
        [d4j, "coverage", "-i", str(logs / "instrumented-classes.txt"), "-t", method],
        fixed,
        logs / f"{label}-coverage.log",
    )
    retained = logs / f"{label}-coverage.xml"
    shutil.copyfile(xml, retained)
    root = ET.parse(retained).getroot()
    classes = root.findall("./packages/package/classes/class")
    line_count = int(root.attrib["lines-valid"])
    covered_lines = int(root.attrib["lines-covered"])
    if not classes or line_count == 0 or not 0 <= covered_lines <= line_count:
        raise ValueError(f"Invalid coverage in {retained}.")
    return {
        "xml_sha256": hashlib.sha256(retained.read_bytes()).hexdigest(),
        "lines_covered": covered_lines,
        "lines_instrumented": line_count,
        "covered_classes": sorted(
            element.attrib["name"]
            for element in classes
            if any(int(line.attrib["hits"]) > 0 for line in element.findall("./lines/line"))
        ),
    }


def _bug(
    d4j: str,
    root: Path,
    project: str,
    source: dict[str, str],
) -> dict[str, object]:
    bug_id = source["bug.id"]
    logs = root / f"{project}-{bug_id}"
    logs.mkdir()
    buggy = logs / "buggy"
    fixed = logs / "fixed"
    for suffix, checkout in (("b", buggy), ("f", fixed)):
        _command(
            [d4j, "checkout", "-p", project, "-v", f"{bug_id}{suffix}", "-w", str(checkout)],
            logs,
            logs / f"checkout-{suffix}.log",
        )
    trigger_output, _ = _command(
        [d4j, "export", "-p", "tests.trigger"], fixed, logs / "export-triggers.log"
    )
    triggers = frozenset(trigger_output.splitlines())
    if not triggers:
        raise ValueError(f"{project}-{bug_id} has no benchmark triggering methods.")
    changes, _ = _command(
        [d4j, "export", "-p", "classes.modified"], fixed, logs / "export-changes.log"
    )
    fixed_suite = _test(d4j, fixed, logs, "fixed-suite")
    buggy_suite = _test(d4j, buggy, logs, "buggy-suite")
    if fixed_suite.failed or buggy_suite.failed != triggers:
        raise ValueError(f"{project}-{bug_id} did not reproduce the benchmark suite verdicts.")

    trigger_classes = {test.split("::", 1)[0] for test in triggers}
    controls = sorted(
        test
        for test in fixed_suite.executed & buggy_suite.executed
        if test.split("::", 1)[0] not in trigger_classes
    )
    if not controls:
        raise ValueError(f"{project}-{bug_id} has no common passing control in another class.")

    compiled_dir, _ = _command(
        [d4j, "export", "-p", "dir.bin.classes"], fixed, logs / "export-production-output.log"
    )
    class_root = fixed / compiled_dir
    classes = sorted(
        ".".join(file.relative_to(class_root).with_suffix("").parts)
        for file in class_root.rglob("*.class")
        if file.name not in {"module-info.class", "package-info.class"}
    )
    if not classes:
        raise ValueError(f"{project}-{bug_id} has no compiled production classes.")
    (logs / "instrumented-classes.txt").write_text("\n".join(classes) + "\n", encoding="utf-8")

    evidence = []
    methods = [(method, "trigger") for method in sorted(triggers)] + [(controls[0], "control")]
    for index, (method, role) in enumerate(methods, 1):
        label = f"method-{index:02d}"
        on_buggy = _test(d4j, buggy, logs, f"{label}-buggy", method)
        on_fixed = _test(d4j, fixed, logs, f"{label}-fixed", method)
        if on_fixed.failed or bool(on_buggy.failed) != (role == "trigger"):
            raise ValueError(f"Unexpected paired verdicts for {project}-{bug_id} {method}.")
        evidence.append(
            {
                "test_id": method,
                "role": role,
                "buggy_verdict": "failed" if on_buggy.failed else "passed",
                "fixed_verdict": "passed",
                "buggy_command_wall_seconds": on_buggy.wall_seconds,
                "fixed_command_wall_seconds": on_fixed.wall_seconds,
                "fixed_coverage": _coverage(d4j, fixed, logs, label, method),
            }
        )

    print(
        f"{project}-{bug_id}: {len(triggers)} triggering methods verified, "
        f"{len(evidence)} methods profiled.",
        flush=True,
    )
    return {
        "bug_id": int(bug_id),
        "report_id": source["report.id"],
        "buggy_revision": source["revision.id.buggy"],
        "fixed_revision": source["revision.id.fixed"],
        "repair_modified_classes": sorted(changes.splitlines()),
        "buggy_suite_methods": len(buggy_suite.executed),
        "fixed_suite_methods": len(fixed_suite.executed),
        "benchmark_triggers": sorted(triggers),
        "instrumented_production_classes": len(classes),
        "methods": evidence,
    }


def _run(args: argparse.Namespace) -> None:
    cohort = json.loads(args.cohort.read_text(encoding="utf-8"))
    project = cohort["project"]
    bug_ids = [str(identifier) for identifier in cohort["bug_ids"]]
    if project != "Cli" or not bug_ids or len(bug_ids) != len(set(bug_ids)):
        raise ValueError("The pilot requires Cli and a nonempty list of distinct bug IDs.")

    executable = shutil.which(args.defects4j)
    if executable is None:
        raise ValueError("Defects4J is unavailable. Use --defects4j or set PATH.")
    d4j = Path(executable).resolve()
    framework = d4j.parents[2]
    output = args.output_directory.resolve()
    output.mkdir(parents=True, exist_ok=False)

    framework_commit, _ = _command(
        ["git", "rev-parse", "HEAD"], framework, output / "defects4j-commit.log"
    )
    if framework_commit != cohort["defects4j_commit"]:
        raise ValueError(f"Expected Defects4J commit {cohort['defects4j_commit']}.")
    code_commit, _ = _command(
        ["git", "rev-parse", "HEAD"], REPOSITORY, output / "implementation-commit.log"
    )
    _command(["java", "-version"], output, output / "java-version.log")
    with (framework / "framework/projects" / project / "active-bugs.csv").open(
        encoding="utf-8", newline=""
    ) as file:
        metadata = {row["bug.id"]: row for row in csv.DictReader(file)}
    if not set(bug_ids) <= metadata.keys():
        raise ValueError("Every pilot bug must be active in the pinned Defects4J release.")

    started = datetime.now(UTC)
    observations = [_bug(str(d4j), output, project, metadata[bug_id]) for bug_id in bug_ids]
    summary = {
        "schema_version": 1,
        "project": project,
        "defects4j_release": cohort["defects4j_release"],
        "defects4j_commit": framework_commit,
        "implementation_commit": code_commit,
        "timezone": TIMEZONE,
        "coverage_revision": "fixed",
        "timing_unit": "defects4j_command_wall_seconds",
        "started_at_utc": started.isoformat(),
        "ended_at_utc": datetime.now(UTC).isoformat(),
        "observations": observations,
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Pilot results: {output / 'summary.json'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", type=Path, default=DEFAULT_COHORT)
    parser.add_argument("--output-directory", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--defects4j", default="defects4j")
    args = parser.parse_args(argv)
    try:
        _run(args)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"Defects4J pilot could not finish: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
