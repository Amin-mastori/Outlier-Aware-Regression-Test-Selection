"""Render reference tables and headless figures from verified replay metrics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib as mpl
import numpy as np
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from scripts.run_dbscan_outlier_sensitivity import SweepPlan

CLI = "defects4j_cli"
PRIOR = "littleproxy_prior_failures"
HOLDOUT = "littleproxy_holdout"
COHORTS = {
    CLI: "Defects4J Cli",
    PRIOR: "LittleProxy earlier failure cohort",
    HOLDOUT: "LittleProxy holdout",
}
METHODS = (
    ("proposed_native", "Native DBSCAN", "#147d73", "o", "-"),
    (
        "proposed_dbscan_change_relevance_with_failure_history",
        "DBSCAN with relevance and history",
        "#3958a5",
        "s",
        "--",
    ),
    ("change_relevance_with_failure_history", "Relevance and history", "#a04629", "^", ":"),
    ("full_pool_knapsack", "Full-pool knapsack", "#253249", "D", "-."),
    ("random", "Random, mean of 30 draws", "#765398", "P", "--"),
)
STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.labelcolor": "#263247",
    "axes.titlecolor": "#172436",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.spines.left": True,
    "axes.edgecolor": "#b2becc",
    "xtick.color": "#344253",
    "ytick.color": "#344253",
    "grid.color": "#dfe5ec",
    "savefig.facecolor": "white",
    "figure.facecolor": "white",
}


def _save(figure: Figure, path: Path) -> None:
    FigureCanvasAgg(figure)
    figure.savefig(path, dpi=240, metadata={"Software": "Regression test selection replay"})


def _budget_axes(axis: Axes, percentages: tuple[int, ...], failing_classes: int) -> None:
    axis.set_xticks(percentages, [f"{value}%" for value in percentages])
    axis.set_yticks(range(failing_classes + 1))
    axis.set_ylim(-0.2, failing_classes + 0.3)
    axis.set_xlabel("Suite-time budget")
    axis.set_ylabel("Failing classes completed by the deadline")
    axis.grid(axis="y", alpha=0.8)
    axis.set_axisbelow(True)


def _equal_budgets(
    directory: Path, metrics: dict[str, Any], percentages: tuple[int, ...], failure_count: int
) -> None:
    figure = Figure(figsize=(8, 4.65), layout="constrained")
    axis = figure.subplots()
    for method, name, color, marker, style in METHODS:
        values = [
            metrics[method][str(value)]["failed_classes_completed_per_draw"]
            for value in percentages
        ]
        axis.plot(
            percentages,
            values,
            label=name,
            color=color,
            marker=marker,
            linestyle=style,
            linewidth=1.8,
            markersize=5,
        )
    _budget_axes(axis, percentages, failure_count)
    axis.set_title("Equal-budget failure detection in Defects4J Cli", loc="left", fontweight="bold")
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncols=2, frameon=False, fontsize=9)
    _save(figure, directory / "cli-equal-budgets.png")


def _outlier_ablation(
    directory: Path,
    cells: dict[tuple[str, float, int, int], dict[str, Any]],
    plan: SweepPlan,
    failure_count: int,
) -> None:
    figure = Figure(figsize=(8, 4.3), layout="constrained")
    axis = figure.subplots()
    base = (CLI, plan.reference.epsilon, plan.reference.min_samples)
    for metric, label, color, style in (
        ("retained_failures", "Outliers eligible", "#147d73", "-"),
        ("dropped_failures", "Outliers excluded", "#a04629", "--"),
    ):
        axis.plot(
            plan.budget_percentages,
            [cells[(*base, value)][metric] for value in plan.budget_percentages],
            label=label,
            color=color,
            linestyle=style,
            marker="o",
            linewidth=2,
        )
    _budget_axes(axis, plan.budget_percentages, failure_count)
    axis.set_title("Native DBSCAN outlier ablation in Defects4J Cli", loc="left", fontweight="bold")
    axis.legend(loc="upper left", frameon=False)
    _save(figure, directory / "cli-outlier-ablation.png")


def _sensitivity_grid(
    directory: Path,
    cells: dict[tuple[str, float, int, int], dict[str, Any]],
    plan: SweepPlan,
    failure_count: int,
    percent: int,
) -> None:
    figure = Figure(figsize=(8.5, 4.75), layout="constrained")
    axes = figure.subplots(1, 2, sharey=True)
    for axis, (label, metric) in zip(
        axes,
        (
            ("Outliers eligible", "retained_failures_common"),
            ("Outliers excluded", "dropped_failures_common"),
        ),
        strict=True,
    ):
        values = np.array(
            [
                [
                    cells[CLI, epsilon, minimum, percent][metric]
                    if cells[CLI, epsilon, minimum, percent]["common_cases"]
                    else np.nan
                    for minimum in plan.min_samples_values
                ]
                for epsilon in plan.epsilon_values
            ]
        )
        image = axis.imshow(values, cmap="cividis", vmin=0, vmax=failure_count, aspect="auto")
        axis.set_xticks(range(len(plan.min_samples_values)), labels=plan.min_samples_values)
        axis.set_yticks(
            range(len(plan.epsilon_values)),
            labels=[f"{value:.2f}" for value in plan.epsilon_values],
        )
        axis.set_xlabel("Minimum samples")
        axis.set_title(label, fontsize=11, loc="left")
        for (row, column), value in np.ndenumerate(values):
            axis.text(
                column,
                row,
                "n/a" if np.isnan(value) else str(int(value)),
                ha="center",
                va="center",
                color="#ffffff" if np.isnan(value) or value < 0.55 * failure_count else "#172436",
                fontsize=10,
            )
    axes[0].set_ylabel("Epsilon")
    figure.colorbar(
        image,
        ax=list(axes),
        label="Failing classes completed",
        ticks=range(failure_count + 1),
        shrink=0.86,
    )
    figure.suptitle(
        f"DBSCAN parameter sensitivity at the {percent}% Cli deadline", fontweight="bold"
    )
    _save(figure, directory / "cli-dbscan-sensitivity.png")


def _pair(row: dict[str, Any]) -> str:
    if row["paired_cases"] == 0:
        return "n/a"
    text = f"{row['retained_failures']} / {row['dropped_failures']}"
    return text if row["paired_cases"] == row["cases"] else f"{text} ({row['paired_cases']} paired)"


def _tables(
    equal: dict[str, Any],
    cells: dict[tuple[str, float, int, int], dict[str, Any]],
    case_counts: dict[str, int],
    failure_counts: dict[str, int],
    plan: SweepPlan,
    percent: int,
) -> str:
    percentages = plan.budget_percentages
    base = plan.reference.epsilon, plan.reference.min_samples
    cohort_rows = "\n".join(
        f"| {name} | {case_counts[cohort]} | {failure_counts[cohort]} |"
        for cohort, name in COHORTS.items()
    )
    budget_header = " | ".join(f"{value}%" for value in percentages)
    budget_alignment = " | ".join("---:" for _ in percentages)
    equal_rows = "\n".join(
        f"| {label} | "
        + " | ".join(
            f"{equal[CLI][method][str(value)]['failed_classes_completed_per_draw']:.2f}".rstrip(
                "0"
            ).rstrip(".")
            for value in percentages
        )
        + " |"
        for method, label, *_ in METHODS
    )
    ablation_rows = "\n".join(
        f"| {value}% | {_pair(cells[CLI, *base, value])} | {_pair(cells[PRIOR, *base, value])} | "
        f"{cells[HOLDOUT, *base, value]['paired_cases']} / {case_counts[HOLDOUT]} |"
        for value in percentages
    )

    def grid_cell(epsilon: float, minimum: int) -> str:
        row = cells[CLI, epsilon, minimum, percent]
        if not row["common_cases"]:
            return "n/a"
        return f"{row['retained_failures_common']} / {row['dropped_failures_common']}"

    grid_header = " | ".join(f"min_samples {value}" for value in plan.min_samples_values)
    grid_alignment = " | ".join("---:" for _ in plan.min_samples_values)
    grid_rows = "\n".join(
        f"| {epsilon:.2f} | "
        + " | ".join(grid_cell(epsilon, value) for value in plan.min_samples_values)
        + " |"
        for epsilon in plan.epsilon_values
    )
    return f"""# Reference Replay Tables

The unit is a failing Java test-class instance observed within its deadline.
The charts and tables are generated from the same replay results.

## Cohorts

| Cohort | Targets | Recorded failing class instances |
| --- | ---: | ---: |
{cohort_rows}

## Equal-budget failure detection in Defects4J Cli

The random baseline reports the mean over 30 draws.

| Method | {budget_header} |
| --- | {budget_alignment} |
{equal_rows}

[Equal-budget figure](figures/cli-equal-budgets.png).

## Outlier ablation at the reference settings

Failure counts give retention / exclusion. The holdout column gives the
number of paired target replays with known outcomes.

| Budget | Defects4J Cli | Earlier LittleProxy failure cohort | LittleProxy holdout known pairs |
| ---: | ---: | ---: | ---: |
{ablation_rows}

[Outlier ablation figure](figures/cli-outlier-ablation.png).

## DBSCAN sensitivity at the {percent}% Cli deadline

Cells give retention / exclusion on the targets with known paired outcomes
under every setting.

| Epsilon | {grid_header} |
| ---: | {grid_alignment} |
{grid_rows}

[Parameter sensitivity figure](figures/cli-dbscan-sensitivity.png).
"""


def render(
    output: Path,
    equal: dict[str, Any],
    sensitivity: list[dict[str, Any]],
    case_counts: dict[str, int],
    failure_counts: dict[str, int],
    plan: SweepPlan,
) -> list[str]:
    cells = {
        (row["cohort"], row["epsilon"], row["min_samples"], row["budget_percent"]): row
        for row in sensitivity
    }
    percent = 30
    directory = output / "figures"
    directory.mkdir()
    with mpl.rc_context(STYLE):
        _equal_budgets(directory, equal[CLI], plan.budget_percentages, failure_counts[CLI])
        _outlier_ablation(directory, cells, plan, failure_counts[CLI])
        _sensitivity_grid(directory, cells, plan, failure_counts[CLI], percent)
    (output / "tables.md").write_text(
        _tables(equal, cells, case_counts, failure_counts, plan, percent),
        encoding="utf-8",
        newline="\n",
    )
    return sorted(path.relative_to(output).as_posix() for path in directory.glob("*.png"))
