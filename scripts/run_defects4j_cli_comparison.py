"""Run a historical-input, class-level Defects4J Cli budget comparison."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.sparse import csr_matrix, vstack

from outlier_aware_rts.data import CoverageMatrix, TestCaseFeatures
from outlier_aware_rts.data.jacoco import build_jacoco_line_coverage_matrix
from outlier_aware_rts.evaluation.comparison import ComparisonSettings, compare_at_equal_budgets
from scripts import run_defects4j_cli_pilot as pilot
from scripts.final_budget_replay import replay
from scripts.run_littleproxy_budget_comparison import _RecordedResult, _write_new

DEFAULT_PLAN = pilot.REPOSITORY / "experiments/final-budget-comparison/plan.json"
AGENT = "org.jacoco.agent-0.8.13-runtime.jar"
CLI = "org.jacoco.cli-0.8.13-nodeps.jar"
JUNIT = "junit-4.13.2.jar"
HAMCREST = "hamcrest-core-1.3.jar"
ADAPTER_FILES = (".defects4j.config", "defects4j.build.properties", "build.xml")
PASSED = re.compile(r"^OK \((\d+) tests?\)$", re.MULTILINE)
FAILED = re.compile(r"^Tests run:\s*(\d+),\s*Failures:\s*(\d+)$", re.MULTILINE)
FAILURE_NAME = re.compile(r"^\d+\) (\w+)\(([\w.$]+)\)$", re.MULTILINE)


@dataclass(frozen=True)
class Build:
    directory: Path
    classes: Path
    test_classes: Path
    source_path: str
    classpath: str


@dataclass(frozen=True)
class ClassRun:
    method_count: int
    failures: frozenset[str]
    seconds: float


@dataclass(frozen=True)
class History:
    durations: tuple[float, ...]
    failed: bool
    coverage: Path


def _build(
    d4j: str, checkout: Path, logs: Path, name: str, *, source_encoding: str | None = None
) -> Build:
    environment = None
    if source_encoding is not None:
        java_options = os.environ.get("JAVA_TOOL_OPTIONS", "")
        environment = {
            "JAVA_TOOL_OPTIONS": f"{java_options} -Dfile.encoding={source_encoding}".strip()
        }
    pilot._command(
        [d4j, "compile"], checkout, logs / f"{name}-compile.log", environment=environment
    )
    properties = {}
    for prop in ("dir.bin.classes", "dir.bin.tests", "dir.src.classes", "cp.test"):
        properties[prop], _ = pilot._command(
            [d4j, "export", "-p", prop], checkout, logs / f"{name}-{prop}.log"
        )
    return Build(
        directory=checkout,
        classes=checkout / properties["dir.bin.classes"],
        test_classes=checkout / properties["dir.bin.tests"],
        source_path=properties["dir.src.classes"],
        classpath=properties["cp.test"],
    )


def _class_run(
    build: Build,
    test_id: str,
    jars: dict[str, Path],
    log: Path,
    *,
    coverage: Path | None = None,
) -> ClassRun:
    command = ["java"]
    if coverage is not None:
        command.append(f"-javaagent:{jars[AGENT]}=destfile={coverage},append=false")
    classpath = os.pathsep.join(
        (
            str(jars[JUNIT]),
            str(jars[HAMCREST]),
            str(build.classes),
            str(build.test_classes),
            build.classpath,
        )
    )
    command.extend(("-cp", classpath, "org.junit.runner.JUnitCore", test_id))
    start = perf_counter()
    result = subprocess.run(
        command,
        cwd=build.directory,
        env={**os.environ, "TZ": pilot.TIMEZONE},
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    elapsed = round(perf_counter() - start, 6)
    log.write_text(result.stdout + "\n" + result.stderr, encoding="utf-8")
    passed = PASSED.search(result.stdout)
    if result.returncode == 0 and passed and int(passed[1]) > 0:
        return ClassRun(int(passed[1]), frozenset(), elapsed)

    failed = FAILED.search(result.stdout)
    failures = frozenset(
        f"{test_class}::{method}" for method, test_class in FAILURE_NAME.findall(result.stdout)
    )
    if (
        result.returncode == 1
        and failed
        and int(failed[1]) >= int(failed[2]) > 0
        and len(failures) == int(failed[2])
    ):
        return ClassRun(int(failed[1]), failures, elapsed)
    raise ValueError(f"Unrecognized JUnit outcome for {test_id}. See {log}")


def _history(
    build: Build,
    candidate_ids: tuple[str, ...],
    jars: dict[str, Path],
    repeats: int,
    logs: Path,
) -> dict[str, History]:
    history = {}
    for i, test_id in enumerate(candidate_ids, 1):
        bytecode = build.test_classes / (test_id.replace(".", "/") + ".class")
        if not bytecode.is_file():
            continue
        label = f"history-{i:02d}"
        samples = [
            _class_run(build, test_id, jars, logs / f"{label}-timing-{repeat + 1}.log")
            for repeat in range(repeats)
        ]
        execution = logs / f"{label}.exec"
        xml = logs / f"{label}.xml"
        instrumented = _class_run(
            build, test_id, jars, logs / f"{label}-instrumented.log", coverage=execution
        )
        if any(
            row.method_count != instrumented.method_count or row.failures != instrumented.failures
            for row in samples
        ):
            raise ValueError(f"Unstable historical outcomes for {test_id}.")
        pilot._command(
            [
                "java",
                "-jar",
                str(jars[CLI]),
                "report",
                str(execution),
                "--classfiles",
                str(build.classes),
                "--xml",
                str(xml),
            ],
            build.directory,
            logs / f"{label}-report.log",
        )
        history[test_id] = History(
            tuple(row.seconds for row in samples), bool(instrumented.failures), xml
        )
    if not history:
        raise ValueError("The historical build has no matching compiled test classes.")
    return history


def _p90(samples: Sequence[float]) -> float:
    return float(np.quantile(samples, 0.9, method="higher"))


def _historical_coverage(
    candidate_ids: tuple[str, ...], reports: dict[str, Path]
) -> CoverageMatrix:
    """Align the historical JaCoCo reports to the target candidate order."""
    measured = build_jacoco_line_coverage_matrix(
        test_ids=tuple(reports), report_paths=list(reports.values())
    )
    indexes = {test: i for i, test in enumerate(measured.test_ids)}
    empty = csr_matrix((1, measured.n_entities), dtype=np.bool_)
    return CoverageMatrix(
        test_ids=candidate_ids,
        entity_ids=measured.entity_ids,
        matrix=vstack(
            [
                measured.matrix[indexes[test]] if test in indexes else empty
                for test in candidate_ids
            ],
            format="csr",
        ),
    )


def _features(
    candidate_ids: tuple[str, ...], profile: dict[str, History], source_path: str, changes: set[str]
) -> tuple[CoverageMatrix, list[TestCaseFeatures]]:
    matrix = _historical_coverage(
        candidate_ids, {test: history.coverage for test, history in profile.items()}
    )
    changed_lines = {
        index
        for index, entity in enumerate(matrix.entity_ids)
        if f"{source_path}/{entity.rsplit(':', 1)[0]}" in changes
    }
    estimates = {test: _p90(row.durations) for test, row in profile.items()}
    fallback = _p90(list(estimates.values()))
    features = []
    for i, test in enumerate(candidate_ids):
        historical = profile.get(test)
        failed = historical is not None and historical.failed
        hits = sum(index in changed_lines for index in matrix.matrix[i].indices)
        features.append(
            TestCaseFeatures(
                test_id=test,
                historical_executions=int(historical is not None),
                historical_failures=int(failed),
                builds_since_last_failure=0 if failed else None,
                change_impact_score=hits / len(changed_lines) if changed_lines else 0.0,
                estimated_duration_seconds=estimates.get(test, fallback),
            )
        )
    return matrix, features


def _run_case(
    d4j: str,
    case_dir: Path,
    bug: dict[str, str],
    settings: ComparisonSettings,
    jars: dict[str, Path],
    repeats: int,
) -> dict[str, object]:
    case_dir.mkdir()
    target = case_dir / "target"
    history = case_dir / "history"
    version = f"{bug['bug.id']}b"
    for label, checkout in (("target", target), ("history", history)):
        pilot._command(
            [d4j, "checkout", "-p", "Cli", "-v", version, "-w", str(checkout)],
            case_dir,
            case_dir / f"{label}-checkout.log",
        )
    target_build = _build(d4j, target, case_dir, "target")
    roster, _ = pilot._command(
        [d4j, "export", "-p", "tests.all"], target, case_dir / "target-roster.log"
    )
    candidates = tuple(sorted(set(roster.splitlines())))
    if not candidates or any(not re.fullmatch(r"[\w.$]+", test) for test in candidates):
        raise ValueError(f"Invalid candidate inventory for Cli-{bug['bug.id']}.")

    buggy_revision = bug["revision.id.buggy"]
    parent, _ = pilot._command(
        ["git", "rev-parse", f"{buggy_revision}^1"], history, case_dir / "historical-parent.log"
    )
    pilot._command(
        ["git", "switch", "--detach", parent], history, case_dir / "historical-source.log"
    )
    for name in ADAPTER_FILES:
        supplied = target / name
        if supplied.is_file():
            (history / name).write_bytes(supplied.read_bytes())
    historical_build = _build(d4j, history, case_dir, "history")
    source_path = historical_build.source_path
    changes_text, _ = pilot._command(
        ["git", "diff", "--name-only", "--no-renames", parent, buggy_revision, "--", source_path],
        history,
        case_dir / "changed-production-files.log",
    )
    changes = set(changes_text.splitlines())
    profile = _history(historical_build, candidates, jars, repeats, case_dir)
    matrix, features = _features(candidates, profile, source_path, changes)
    historical_rates = {
        test.test_id: Fraction(test.historical_failures, test.historical_executions or 1)
        for test in features
    }
    comparison = compare_at_equal_budgets(
        matrix, features, settings=settings, failure_rates_when_no_change=historical_rates
    )
    reference = {
        "bug": f"Cli-{bug['bug.id']}",
        "buggy_revision": buggy_revision,
        "historical_parent": parent,
        "source_changes": sorted(changes),
        "test_features": [row.model_dump(mode="json") for row in features],
        "historical_samples": {test: row.durations for test, row in profile.items()},
        "cold_start_tests": sorted(set(candidates) - profile.keys()),
        "comparison": comparison.model_dump(mode="json"),
    }
    plan_path = case_dir / "selections.json"
    _write_new(plan_path, reference)
    print(
        f"{reference['bug']}: froze {len(candidates)} candidates "
        f"with {len(profile)} historical rows.",
        flush=True,
    )

    suite = pilot._test(d4j, target, case_dir, "official-target-suite")
    trigger_text, _ = pilot._command(
        [d4j, "export", "-p", "tests.trigger"], target, case_dir / "official-trigger-list.log"
    )
    expected_failed = frozenset(trigger_text.splitlines())
    method_counts = Counter(test.split("::", 1)[0] for test in suite.executed)
    if method_counts.keys() != set(candidates) or suite.failed != expected_failed:
        raise ValueError(
            f"{reference['bug']} did not match the official target roster and failures."
        )

    observed = {}
    failing_methods = set()
    for i, test in enumerate(candidates, 1):
        run = _class_run(target_build, test, jars, case_dir / f"target-class-{i:02d}.log")
        if run.method_count != method_counts[test]:
            raise ValueError(f"JUnit class inventory for {test} differs from the benchmark.")
        observed[test] = _RecordedResult(seconds=run.seconds, failed=bool(run.failures))
        failing_methods.update(run.failures)
    if failing_methods != expected_failed:
        raise ValueError(f"{reference['bug']} did not reproduce the benchmark's failed methods.")

    result = {
        "bug": reference["bug"],
        "buggy_revision": buggy_revision,
        "historical_parent": parent,
        "failing_methods": sorted(failing_methods),
        "failing_classes": sorted(test for test, row in observed.items() if row.failed),
        "total_candidates": len(candidates),
        "historical_profiles": len(profile),
        "cold_start_tests": reference["cold_start_tests"],
        "positive_change_candidates": sum(test.change_impact_score > 0 for test in features),
        "selections_sha256": hashlib.sha256(plan_path.read_bytes()).hexdigest(),
        "target_results": {test: row.model_dump(mode="json") for test, row in observed.items()},
        "runs": replay(comparison, observed),
    }
    _write_new(case_dir / "evaluation.json", result)
    print(
        f"{reference['bug']}: verified {len(failing_methods)} failed methods "
        f"and scored {len(comparison.runs)} selections.",
        flush=True,
    )
    return {key: value for key, value in result.items() if key not in {"runs", "target_results"}}


def _run(args: argparse.Namespace) -> None:
    plan = json.loads(args.plan.read_bytes())
    configuration = plan["cli"]
    cohort = json.loads((pilot.REPOSITORY / configuration["cohort"]).read_bytes())
    jars = {}
    for jar, checksum in configuration["jars"].items():
        subdirectory = "junit" if jar in {JUNIT, HAMCREST} else "jacoco"
        path = (args.java_tools / subdirectory / jar).resolve()
        if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError(f"{jar} does not match the pinned tool.")
        jars[jar] = path

    d4j = args.defects4j.resolve()
    framework = d4j.parents[2]
    output = args.output_directory.resolve()
    output.mkdir(parents=True, exist_ok=False)
    commit, _ = pilot._command(
        ["git", "rev-parse", "HEAD"], framework, output / "defects4j-commit.log"
    )
    if commit != cohort["defects4j_commit"]:
        raise ValueError("The Defects4J checkout does not match the pilot cohort.")
    pilot._command(["java", "-version"], output, output / "java-version.log")
    java_log = (output / "java-version.log").read_text(encoding="utf-8")
    if not re.search(rf'\bversion "{configuration["benchmark_java_major"]}(?:[."])', java_log):
        raise ValueError("Set JAVA_HOME and PATH to the pinned Java major version.")
    with (framework / "framework/projects/Cli/active-bugs.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        bugs = {int(row["bug.id"]): row for row in csv.DictReader(stream)}
    repeats = configuration["historical_duration_repetitions"]
    if cohort["project"] != "Cli" or repeats < 2:
        raise ValueError("The comparison requires the Cli pilot and repeated historical timings.")
    settings = ComparisonSettings.model_validate(plan["comparison"])
    summaries = [
        _run_case(str(d4j), output / f"Cli-{bug}", bugs[bug], settings, jars, repeats)
        for bug in cohort["bug_ids"]
    ]
    _write_new(
        output / "summary.json",
        {
            "defects4j_commit": commit,
            "plan_sha256": hashlib.sha256(args.plan.read_bytes()).hexdigest(),
            "cases": summaries,
        },
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    parser.add_argument("--defects4j", type=Path, required=True)
    parser.add_argument("--java-tools", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        _run(args)
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
