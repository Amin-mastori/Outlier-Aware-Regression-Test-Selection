"""Verify live captures and aggregate comparable time, memory, and failures."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from statistics import median
from typing import Any

from outlier_aware_rts.evaluation.deadline_accounting import Completion, account_deadline
from outlier_aware_rts.evaluation.measurement import Measurement
from scripts.end_to_end_inputs import Study
from scripts.end_to_end_selection import Decision, decide, restore_snapshot

TIMELINES = ("execution_only", "prepared_features", "from_extraction", "from_checkout")


def _trial_key(row: Decision) -> tuple[str, str, int]:
    return row.pool, row.scorer, row.budget_percent


def _case(study: Study, case: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    target = case["target"]
    target_id = f"{target['project']}-{target['bug']}"
    snapshot = restore_snapshot(case)
    llm = case["llm"]
    if llm["model_sha256"] != study.llm_plan.model.sha256:
        raise ValueError(f"{target_id} has scores from a different model.")
    selection = decide(study, snapshot, lambda _: tuple(llm["scores"]))
    if llm["prompts_sha256"] != selection.llm_inputs_sha256:
        raise ValueError(f"The pre-target prompts changed for {target_id}.")
    if case["noise_ids"] != {key: list(value) for key, value in selection.noise.items()}:
        raise ValueError(f"The outlier labels changed for {target_id}.")

    expected = {_trial_key(row): row for row in selection.decisions}
    failing = {method.split("::", 1)[0] for method in case["official_failing_methods"]}
    if not failing or not failing <= set(snapshot.coverage.test_ids):
        raise ValueError(f"{target_id} has invalid verified failing classes.")
    if set(case["official_class_counts"]) != set(snapshot.coverage.test_ids):
        raise ValueError(f"{target_id} has a different official test roster.")

    preparation = Measurement.model_validate(case["checkout_build"])
    extraction = Measurement.model_validate(case["feature_extraction"])
    phases = {
        name: Measurement.model_validate(row) for name, row in case["decision_phases"].items()
    }
    output = []
    for trial in case["trials"]:
        decision = Decision.model_validate(trial["decision"])
        reference = expected.pop(_trial_key(decision), None)
        if reference != decision:
            raise ValueError(
                f"The budgeted selection changed for {target_id}: {_trial_key(decision)}."
            )
        if decision.estimated_seconds > decision.budget_seconds:
            raise ValueError(f"The selection for {target_id} exceeds its estimated budget.")
        events = tuple(Completion.model_validate(event) for event in trial["events"])
        if tuple(event.test_id for event in events) != decision.tests or any(
            event.failed != (event.test_id in failing) for event in events
        ):
            raise ValueError(
                f"The live executions differ from the plan or verified suite for {target_id}."
            )
        solver = Measurement.model_validate(trial["solver"])
        execution = Measurement.model_validate(trial["execution"])
        ready = (*[phases[name] for name in decision.phase_names], solver)
        stages = (
            (),
            ready,
            (extraction, *ready),
            (preparation, extraction, *ready),
        )
        timelines = {
            label: account_deadline(
                budget_ns=decision.budget_ns,
                before_execution=pre,
                execution=execution,
                events=events,
            ).model_dump(mode="json")
            for label, pre in zip(TIMELINES, stages, strict=True)
        }
        output.append(
            {
                "target": target_id,
                "project": target["project"],
                "pool": decision.pool,
                "scorer": decision.scorer,
                "budget_percent": decision.budget_percent,
                "budget_seconds": decision.budget_seconds,
                "reference_failures": len(failing),
                "selected_count": len(events),
                "selected_failures": sum(event.failed for event in events),
                "decision_wall_ns": sum(item.wall_ns for item in ready),
                "decision_peak_rss_bytes": max(item.peak_rss_bytes for item in ready),
                "timelines": timelines,
            }
        )
    if expected:
        raise ValueError(f"Missing live runs for {target_id}.")

    info = {
        "target": target_id,
        "project": target["project"],
        "bug": target["bug"],
        "revision": target["revision"],
        "historical_parent": case["historical_parent"],
        "candidates": len(snapshot.rows),
        "historical_profiles": case["historical_profiles"],
        "failing_classes": sorted(failing),
        "checkout_build": preparation.model_dump(mode="json"),
        "feature_extraction": extraction.model_dump(mode="json"),
        "llm_scoring": phases["llm"].model_dump(mode="json"),
        "llm_unique_prompts": llm["unique_prompts"],
        "llm_startup_seconds": llm["startup_seconds"],
    }
    return info, output


def _arms(trials: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str, int], list[dict[str, Any]]] = defaultdict(list)
    for row in trials:
        key = (row["pool"], row["scorer"], row["budget_percent"])
        groups[row["project"], *key].append(row)
        groups["all", *key].append(row)
    result = []
    for (cohort, pool, scorer, point), rows in sorted(groups.items()):
        entries = {}
        for label in TIMELINES:
            phases = [row["timelines"][label] for row in rows]
            entries[label] = {
                "detected_failures": sum(len(phase["failed"]) for phase in phases),
                "detected_targets": sum(bool(phase["failed"]) for phase in phases),
                "overruns": sum(phase["overrun"] for phase in phases),
                "median_wall_ns": median(phase["wall_ns"] for phase in phases),
                "median_peak_rss_bytes": median(phase["peak_rss_bytes"] for phase in phases),
                "maximum_peak_rss_bytes": max(phase["peak_rss_bytes"] for phase in phases),
            }
        result.append(
            {
                "cohort": cohort,
                "pool": pool,
                "scorer": scorer,
                "budget_percent": point,
                "targets": len(rows),
                "reference_failures": sum(row["reference_failures"] for row in rows),
                "selected_failures": sum(row["selected_failures"] for row in rows),
                "median_decision_wall_ns": median(row["decision_wall_ns"] for row in rows),
                "median_decision_peak_rss_bytes": median(
                    row["decision_peak_rss_bytes"] for row in rows
                ),
                "timelines": entries,
            }
        )
    return result


def _paired(trials: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in trials:
        groups[row["pool"], row["scorer"], row["budget_percent"]][row["target"]] = row
    result = []
    for (pool, scorer, point), rows in sorted(groups.items()):
        if pool == "unclustered" and scorer == "linear_risk":
            continue
        control = (pool, "linear_risk") if scorer == "llm" else ("unclustered", "linear_risk")
        matched = groups[*control, point]
        comparisons = {}
        for label in TIMELINES:
            deltas = [
                len(row["timelines"][label]["failed"])
                - len(matched[target]["timelines"][label]["failed"])
                for target, row in rows.items()
            ]
            comparisons[label] = {
                "detection_delta": sum(deltas),
                "wins": sum(value > 0 for value in deltas),
                "ties": sum(value == 0 for value in deltas),
                "losses": sum(value < 0 for value in deltas),
            }
        result.append(
            {
                "pool": pool,
                "scorer": scorer,
                "control": list(control),
                "budget_percent": point,
                "timelines": comparisons,
            }
        )
    return result


def summarize(study: Study, evidence: dict[str, Any], fingerprint: str) -> dict[str, Any]:
    cases = evidence["cases"]
    if (
        evidence["schema_version"] != 1
        or evidence["plan_sha256"] != study.sha
        or [case["target"] for case in cases]
        != [target.model_dump(mode="json") for target in study.plan.targets]
        or any(case["plan_sha256"] != study.sha for case in cases)
    ):
        raise ValueError("The live evidence is from a different registered study.")
    info, trials = [], []
    for case in cases:
        row, entries = _case(study, case)
        info.append(row)
        trials.extend(entries)
    return {
        "plan_sha256": study.sha,
        "observations_sha256": fingerprint,
        "trial_count": len(trials),
        "live_class_invocations": sum(trial["selected_count"] for trial in trials),
        "cases": info,
        "arms": _arms(trials),
        "paired": _paired(trials),
    }
