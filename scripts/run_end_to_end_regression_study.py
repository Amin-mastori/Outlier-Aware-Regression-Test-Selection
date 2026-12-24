"""Run registered independent releases through metered selection and live tests."""

from __future__ import annotations

import argparse
import gzip
import json
import random
import tempfile
from collections import Counter
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from time import perf_counter_ns
from typing import Any

from outlier_aware_rts.evaluation.deadline_accounting import Completion
from outlier_aware_rts.evaluation.local_llm import serve_model
from outlier_aware_rts.evaluation.measurement import measure_tree
from scripts import reproduce_results as reproduction
from scripts import run_defects4j_cli_comparison as java
from scripts import run_defects4j_cli_pilot as pilot
from scripts.end_to_end_inputs import (
    EXPERIMENT,
    JavaTools,
    Study,
    Target,
    java_tools,
    load_study,
    write_json,
)
from scripts.end_to_end_results import summarize
from scripts.end_to_end_selection import Decision, Snapshot, decide, restore_snapshot
from scripts.run_littleproxy_budget_comparison import _sha


def _load_input_record(
    path: Path, context: Study, target: Target
) -> tuple[dict[str, Any], Snapshot]:
    record = json.loads(path.read_bytes())
    if record["plan_sha256"] != context.sha or record["target"] != target.model_dump(mode="json"):
        raise ValueError(f"{target.name} has different pre-target inputs.")
    return record, restore_snapshot(record)


def _build(record: dict[str, Any]) -> java.Build:
    build = record["target_build"]
    return java.Build(
        Path(build["directory"]),
        Path(build["classes"]),
        Path(build["test_classes"]),
        build["source_path"],
        build["classpath"],
    )


def _reference_suite(
    tools: JavaTools, build: java.Build, ids: tuple[str, ...], logs: Path
) -> tuple[Counter[str], frozenset[str]]:
    suite = pilot._test(tools.defects4j, build.directory, logs, "official-target-suite")
    trigger_text, _ = pilot._command(
        [tools.defects4j, "export", "-p", "tests.trigger"],
        build.directory,
        logs / "official-trigger-list.log",
    )
    expected = frozenset(trigger_text.splitlines())
    class_counts = Counter(test.split("::", 1)[0] for test in suite.executed)
    if not expected or suite.failed != expected or class_counts.keys() != set(ids):
        raise ValueError("The live suite did not match the pinned candidate roster and failures.")
    return class_counts, expected


def _execute(
    decision: Decision,
    build: java.Build,
    jars: dict[str, Path],
    counts: Counter[str],
    failing: dict[str, frozenset[str]],
    logs: Path,
) -> tuple[Completion, ...]:
    start = perf_counter_ns()
    events = []
    for index, name in enumerate(decision.tests, 1):
        run = java._class_run(build, name, jars, logs / f"class-{index:02d}.log")
        elapsed = perf_counter_ns() - start
        if run.method_count != counts[name] or run.failures != failing[name]:
            raise ValueError(f"The live JUnit outcome differs from the verified suite for {name}.")
        events.append(Completion(test_id=name, elapsed_ns=elapsed, failed=bool(run.failures)))
    return tuple(events)


def _case(
    study: Study,
    target: Target,
    tools: JavaTools,
    input_file: Path,
    logs: Path,
    server: Path,
    weights: Path,
) -> dict[str, Any]:
    sample = study.plan.memory_sample_interval_seconds
    (record, snapshot), loading = measure_tree(
        partial(_load_input_record, input_file, study, target), interval_seconds=sample
    )
    meters = {"load_features": loading}
    model_evidence: dict[str, Any] = {}

    def infer(rows: tuple[str, ...]) -> tuple[float, ...]:
        with serve_model(server, weights, study.llm_plan.model, logs / "llama-server.log") as model:
            scores = {row: model.score(row) for row in dict.fromkeys(rows)}
            model_evidence.update(
                runtime=model.version,
                startup_seconds=round(model.startup_seconds, 6),
                unique_prompts=len(scores),
                model_sha256=study.llm_plan.model.sha256,
            )
        return tuple(scores[row] for row in rows)

    selected = decide(study, snapshot, infer, meter=meters)
    frozen = [
        {"decision": decision.model_dump(mode="json"), "solver": measured.model_dump(mode="json")}
        for decision, measured in zip(selected.decisions, selected.solver_phases, strict=True)
    ]
    write_json(logs / "selections-before-outcomes.json", frozen)

    build = _build(record)
    counts, expected = _reference_suite(tools, build, snapshot.coverage.test_ids, logs)
    failing = {
        test: frozenset(item for item in expected if item.split("::", 1)[0] == test)
        for test in counts
    }
    order = list(range(len(selected.decisions)))
    random.Random(study.plan.execution_order_seed ^ int(target.revision[:8], 16)).shuffle(order)
    live = []
    for i, index in enumerate(order, 1):
        decision = selected.decisions[index]
        phase_logs = logs / f"arm-{i:02d}"
        phase_logs.mkdir()
        events, execution = measure_tree(
            partial(_execute, decision, build, tools.jars, counts, failing, phase_logs),
            interval_seconds=sample,
        )
        live.append(
            frozen[index]
            | {
                "execution": execution.model_dump(mode="json"),
                "events": [event.model_dump(mode="json") for event in events],
            }
        )
        print(
            f"{target.name} {i:02d}/{len(order)}: {decision.pool} {decision.scorer} "
            f"{decision.budget_percent}%, {len(events)} classes, {execution.wall_ns / 1e9:.3f}s",
            flush=True,
        )

    published = {key: value for key, value in record.items() if key != "target_build"}
    return published | {
        "official_class_counts": dict(sorted(counts.items())),
        "official_failing_methods": sorted(expected),
        "decision_phases": {name: item.model_dump(mode="json") for name, item in meters.items()},
        "noise_ids": selected.noise,
        "llm": model_evidence
        | {
            "prompts_sha256": selected.llm_inputs_sha256,
            "scores": selected.llm_scores,
        },
        "trials": live,
    }


def _capture(study: Study, args: argparse.Namespace) -> None:
    base = args.output_directory.resolve()
    base.mkdir(parents=True, exist_ok=True)
    tools = java_tools(study, args.defects4j, args.java_tools, base)
    capture_targets = {target.name for target in study.plan.targets}
    if args.target and not set(args.target) <= capture_targets:
        raise ValueError("An unregistered target cannot be measured under this plan.")
    for target in study.plan.targets:
        if args.target and target.name not in args.target:
            continue
        file = base / f"{target.name}.json"
        if file.exists():
            previous = json.loads(file.read_bytes())
            if previous["plan_sha256"] != study.sha or previous["target"] != target.model_dump(
                mode="json"
            ):
                raise ValueError(f"Existing live timings for {target.name} have different inputs.")
            continue
        logs = Path(tempfile.mkdtemp(prefix=f"{target.name}-live-", dir=base))
        observed = _case(
            study,
            target,
            tools,
            args.inputs_directory / f"{target.name}.json",
            logs,
            args.llama_server,
            args.weights,
        )
        write_json(file, observed)

    files = [base / f"{target.name}.json" for target in study.plan.targets]
    if all(file.is_file() for file in files):
        evidence = {
            "schema_version": 1,
            "plan_sha256": study.sha,
            "java": tools.java_version,
            "platform": json.loads((args.inputs_directory / "environment.json").read_bytes())[
                "platform"
            ],
            "cases": [json.loads(file.read_bytes()) for file in files],
        }
        artifact = base / "observations.json.gz"
        artifact.write_bytes(gzip.compress(reproduction._canonical(evidence), mtime=0))
        print(
            f"Captured {sum(len(case['trials']) for case in evidence['cases'])} live selections.",
            flush=True,
        )


def _replay(study: Study, args: argparse.Namespace) -> None:
    raw = args.observations.read_bytes()
    evidence = json.loads(gzip.decompress(raw))
    result = summarize(study, evidence, _sha(raw))
    output = args.output_directory
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "summary.json", result)
    if args.verify_published:
        expected = json.loads((EXPERIMENT / "reference-results.json").read_bytes())
        if result != expected:
            raise ValueError("The captured study does not reproduce the published results.")
    print(
        f"Verified {result['trial_count']} measured runs on "
        f"{len(result['cases'])} registered targets.",
        flush=True,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=EXPERIMENT / "plan.json")
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("capture", help="Run the real local model and live JVM tests.")
    capture.add_argument("--inputs-directory", type=Path, required=True)
    capture.add_argument("--defects4j", type=Path, required=True)
    capture.add_argument("--java-tools", type=Path, required=True)
    capture.add_argument("--llama-server", type=Path, required=True)
    capture.add_argument("--weights", type=Path, required=True)
    capture.add_argument("--target", action="append")
    replay = commands.add_parser(
        "replay", help="Verify selectors and deadline accounting from captured runs."
    )
    replay.add_argument("--observations", type=Path, default=EXPERIMENT / "observations.json.gz")
    replay.add_argument("--verify-published", action="store_true")
    for command in (capture, replay):
        command.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args(argv)
    study = load_study(args.plan)
    if args.command == "capture":
        _capture(study, args)
    else:
        _replay(study, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
