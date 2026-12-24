"""Construct and meter pre-target features on the registered Defects4J holdout."""

from __future__ import annotations

import argparse
import csv
import json
import platform
import re
import tempfile
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from outlier_aware_rts.data import CoverageMatrix, TestCaseFeatures
from outlier_aware_rts.evaluation.measurement import measure_tree
from scripts import reproduce_results as reproduction
from scripts import run_defects4j_cli_comparison as java
from scripts import run_defects4j_cli_pilot as pilot
from scripts import run_density_clustering_comparison as density
from scripts import run_llm_clustering_comparison as llm
from scripts.run_littleproxy_budget_comparison import _sha

EXPERIMENT = pilot.REPOSITORY / "experiments/end-to-end-regression-study"


class Benchmark(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    release: str
    commit: str = Field(pattern=r"^[a-f0-9]{40}$")
    java_major: int
    timezone: str


class Target(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    project: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9]*$")
    bug: int = Field(gt=0)
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    issue: str

    @property
    def name(self) -> str:
        return f"{self.project}-{self.bug}"


class Plan(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1]
    defects4j: Benchmark
    targets: tuple[Target, ...]
    historical_duration_repetitions: int = Field(ge=2)
    budget_percentages: tuple[int, ...]
    jaccard_weight: float = Field(ge=0, le=1)
    density_plan_sha256: str
    llm_plan_sha256: str
    distance_views: tuple[str, ...]
    memory_sample_interval_seconds: float = Field(gt=0)
    execution_order_seed: int


@dataclass(frozen=True)
class Study:
    plan: Plan
    sha: str
    density_plan: density.Plan
    llm_plan: llm.Plan


@dataclass(frozen=True)
class JavaTools:
    defects4j: str
    jars: dict[str, Path]
    java_version: str


@dataclass(frozen=True)
class Workspace:
    target: java.Build
    history: java.Build
    parent: str
    candidates: tuple[str, ...]


def write_json(path: Path, data: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_study(plan_path: Path) -> Study:
    raw = plan_path.read_bytes()
    plan = Plan.model_validate_json(raw)
    density_raw = (density.EXPERIMENT / "plan.json").read_bytes()
    llm_raw = (llm.EXPERIMENT / "plan.json").read_bytes()
    density_plan = density.Plan.model_validate_json(density_raw)
    llm_plan = llm.Plan.model_validate_json(llm_raw)
    if (
        _sha(density_raw) != plan.density_plan_sha256
        or _sha(llm_raw) != plan.llm_plan_sha256
        or plan.budget_percentages != density_plan.budget_percentages
        or plan.distance_views != llm_plan.distance_views
    ):
        raise ValueError("The study must keep the previous budgets, clusterers, and pinned model.")
    if not plan.targets or len({target.name for target in plan.targets}) != len(plan.targets):
        raise ValueError("Every registered target must occur exactly once.")
    if len({target.revision for target in plan.targets}) != len(plan.targets):
        raise ValueError("A buggy revision occurs more than once.")
    return Study(plan, _sha(raw), density_plan, llm_plan)


def java_tools(study: Study, defects4j: Path, jars_root: Path, logs: Path) -> JavaTools:
    d4j = defects4j.resolve()
    framework = d4j.parents[2]
    commit, _ = pilot._command(["git", "rev-parse", "HEAD"], framework, logs / "defects4j.log")
    if commit != study.plan.defects4j.commit or study.plan.defects4j.timezone != pilot.TIMEZONE:
        raise ValueError("The benchmark version or timezone differs from the registered plan.")
    pilot._command(["java", "-version"], logs, logs / "java.log")
    version = (logs / "java.log").read_text(encoding="utf-8").strip()
    if not re.search(rf'\bversion "{study.plan.defects4j.java_major}(?:[."])', version):
        raise ValueError("Set JAVA_HOME and PATH to the registered Java major version.")
    for target in study.plan.targets:
        revisions = framework / "framework/projects" / target.project / "active-bugs.csv"
        with revisions.open(encoding="utf-8", newline="") as stream:
            catalog = {int(row["bug.id"]): row for row in csv.DictReader(stream)}
        row = catalog[target.bug]
        if (row["revision.id.buggy"], row["report.id"]) != (target.revision, target.issue):
            raise ValueError(f"{target.name} differs from the pinned Defects4J catalog.")

    pinned = json.loads(java.DEFAULT_PLAN.read_bytes())["cli"]["jars"]
    jars = {}
    for jar, checksum in pinned.items():
        folder = "junit" if jar in {java.JUNIT, java.HAMCREST} else "jacoco"
        path = (jars_root / folder / jar).resolve()
        if _sha(path.read_bytes()) != checksum:
            raise ValueError(f"{jar} differs from the pinned tool jar.")
        jars[jar] = path
    return JavaTools(str(d4j), jars, version)


def _workspace(tools: JavaTools, target: Target, output: Path) -> Workspace:
    target_dir = output / "target"
    history_dir = output / "history"
    for label, checkout in (("target", target_dir), ("history", history_dir)):
        pilot._command(
            [
                tools.defects4j,
                "checkout",
                "-p",
                target.project,
                "-v",
                f"{target.bug}b",
                "-w",
                str(checkout),
            ],
            output,
            output / f"{label}-checkout.log",
        )

    parent, _ = pilot._command(
        ["git", "rev-parse", f"{target.revision}^1"], history_dir, output / "parent.log"
    )
    pilot._command(
        ["git", "switch", "--detach", parent], history_dir, output / "history-source.log"
    )
    adapters: tuple[str, ...] = java.ADAPTER_FILES
    if (
        target.project == "Csv"
        and (target_dir / "maven-build.xml").is_file()
        and not (history_dir / "maven-build.xml").exists()
    ):
        # Defects4J supplies these generated Ant files for the buggy checkout.
        # Reuse the build adapter only when the historical POM is identical.
        if (target_dir / "pom.xml").read_bytes() != (history_dir / "pom.xml").read_bytes():
            raise ValueError(f"{target.name} has different historical Maven build metadata.")
        adapters += ("maven-build.xml", "maven-build.properties")
    for name in adapters:
        supplied = target_dir / name
        if supplied.is_file():
            (history_dir / name).write_bytes(supplied.read_bytes())

    target_build = java._build(tools.defects4j, target_dir, output, "target")
    # The historical Cli-13 tests contain Windows-1252 smart quotes.
    source_encoding = "windows-1252" if target.name == "Cli-13" else None
    history = java._build(
        tools.defects4j, history_dir, output, "history", source_encoding=source_encoding
    )
    roster, _ = pilot._command(
        [tools.defects4j, "export", "-p", "tests.all"], target_dir, output / "target-roster.log"
    )
    candidates = tuple(sorted(set(roster.splitlines())))
    if not candidates or any(not re.fullmatch(r"[\w.$]+", test) for test in candidates):
        raise ValueError(f"Invalid candidate inventory for {target.name}.")
    return Workspace(target_build, history, parent, candidates)


def _extract(
    study: Study, tools: JavaTools, target: Target, workspace: Workspace, output: Path
) -> tuple[CoverageMatrix, list[TestCaseFeatures], int]:
    changes, _ = pilot._command(
        [
            "git",
            "diff",
            "--name-only",
            "--no-renames",
            workspace.parent,
            target.revision,
            "--",
            workspace.history.source_path,
        ],
        workspace.history.directory,
        output / "production-diff.log",
    )
    profile = java._history(
        workspace.history,
        workspace.candidates,
        tools.jars,
        study.plan.historical_duration_repetitions,
        output,
    )
    matrix, features = java._features(
        workspace.candidates, profile, workspace.history.source_path, set(changes.splitlines())
    )
    return matrix, features, len(profile)


def _save_inputs(context: Study, tools: JavaTools, target: Target, staging: Path) -> dict[str, Any]:
    folder = Path(tempfile.mkdtemp(prefix=f"{target.name}-", dir=staging))
    sampling = context.plan.memory_sample_interval_seconds
    workspace, preparation = measure_tree(
        partial(_workspace, tools, target, folder), interval_seconds=sampling
    )
    (coverage, features, profiled), extraction = measure_tree(
        partial(_extract, context, tools, target, workspace, folder), interval_seconds=sampling
    )
    target_build = asdict(workspace.target)
    return {
        "plan_sha256": context.sha,
        "target": target.model_dump(mode="json"),
        "historical_parent": workspace.parent,
        "target_build": {
            name: str(value) if isinstance(value, Path) else value
            for name, value in target_build.items()
        },
        "coverage_patterns": reproduction._coverage_patterns(coverage),
        "features": [row.model_dump(mode="json") for row in features],
        "historical_profiles": profiled,
        "checkout_build": preparation.model_dump(mode="json"),
        "feature_extraction": extraction.model_dump(mode="json"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=EXPERIMENT / "plan.json")
    parser.add_argument("--defects4j", type=Path, required=True)
    parser.add_argument("--java-tools", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--target", action="append", help="Prepare these registered targets only.")
    args = parser.parse_args()
    context = load_study(args.plan)
    out = args.output_directory.resolve()
    out.mkdir(parents=True, exist_ok=True)
    tools = java_tools(context, args.defects4j, args.java_tools, out)
    expected = {target.name for target in context.plan.targets}
    if args.target and not set(args.target) <= expected:
        raise ValueError("A requested target is absent from the registered cohort.")
    write_json(
        out / "environment.json", {"java": tools.java_version, "platform": platform.platform()}
    )
    for target in context.plan.targets:
        if args.target and target.name not in args.target:
            continue
        file = out / f"{target.name}.json"
        if file.exists():
            previous = json.loads(file.read_bytes())
            if previous["plan_sha256"] != context.sha or previous["target"] != target.model_dump(
                mode="json"
            ):
                raise ValueError(f"Existing measurements for {target.name} have different inputs.")
            continue
        measured = _save_inputs(context, tools, target, out)
        write_json(file, measured)
        print(
            f"{target.name}: {len(measured['features'])} candidates, "
            f"{measured['historical_profiles']} historical profiles, "
            f"feature extraction {measured['feature_extraction']['wall_ns'] / 1e9:.3f}s",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
