# Risk- and Outlier-Aware Regression Test Selection

A reproducible research implementation of regression test selection using density-based clustering, explicit outlier management, change relevance, historical failure information, and hard execution-time budgets.

## Research Objective

The project investigates whether risk-guided selection from cluster representatives and outliers can select effective and diverse regression tests under limited execution time while reducing the risk of excluding rare but fault-revealing test cases.

The implementation is intended to support:

* a master's thesis in software testing;
* controlled experiments on real software faults;
* comparison with classical clustering, history-based, coverage-based, and semantic approaches;
* a reproducible replication package for future publication.

## Proposed Method

Each test case is represented using:

* a sparse binary coverage vector;
* execution-time information;
* historical failure frequency;
* failure recency;
* relevance to recently changed program entities.

The proposed combined distance is:

```math
d(t_i,t_j)=
\alpha\,d_{\mathrm{Jaccard}}(cov_i,cov_j)
+
(1-\alpha)\,d_{\mathrm{numeric}}(meta_i,meta_j),
\quad 0\leq\alpha\leq1
```

DBSCAN is used to identify dense groups of similar tests and explicitly label noise or outlier tests. Cluster medoids and risk-relevant outliers are then considered by a budget-constrained selection policy.

Execution cost is treated as a hard budget constraint rather than being penalized repeatedly inside the risk score.

## Research Status

The studies below follow the project from data preparation through the matched comparison of density-based clusterers. The [LittleProxy retrospective run](docs/protocol/littleproxy-retrospective.md) checks the selection pipeline, and the [chronology audit](docs/protocol/littleproxy-chronology.md) records which CI builds have usable temporal evidence. Parameters, datasets, baselines, and evaluation rules are provisional until the research protocol is frozen.

The [historical coverage replay](docs/protocol/littleproxy-historical-coverage.md)
reconstructs coverage from a separate earlier LittleProxy revision and records
the available CI timing evidence.

The [LittleProxy equal-budget comparison](docs/protocol/littleproxy-budget-comparison.md)
reports a controlled single-target reconstruction, including the distinction
between estimated selection budgets and recorded target runtimes.

The [cluster coverage fill experiment](docs/protocol/littleproxy-cluster-coverage-fill.md)
measures an optional admission rule for additional cluster members using the
same budgets on the LittleProxy development case.

The [LittleProxy historical duration study](docs/protocol/littleproxy-historical-duration.md) compares one-job, median,
and P90 cost estimates using the same execution deadlines.

The [LittleProxy multi-target comparison](docs/protocol/littleproxy-multitarget.md)
uses the same selectors and execution deadlines on four additional revisions.

The [LittleProxy failure-target comparison](docs/protocol/littleproxy-failure-targets.md)
reports which recorded failures complete under those deadlines.

The [DBSCAN change-relevance comparison](docs/protocol/littleproxy-dbscan-relevance.md)
repeats those deadlines with a ranking that gives DBSCAN nominations priority in ties.

The [additional LittleProxy failure-target comparison](docs/protocol/littleproxy-relevance-new-failure-targets.md)
repeats the paired ranking comparison on six new historical revisions.

The [LittleProxy P90 reassessment](docs/protocol/littleproxy-failure-p90.md)
traces missed failures and repeats both rankings using historical P90 costs.

The [LittleProxy relevance-per-second comparison](docs/protocol/littleproxy-relevance-per-second.md)
tests whether dividing change relevance by P90 duration improves failure detection.

The [LittleProxy failure-history comparison](docs/protocol/littleproxy-history-fallback.md)
tests a historical failure-rate fallback for targets with zero change relevance.

The [Defects4J Cli feasibility pilot](docs/protocol/defects4j-cli-pilot.md) records
paired developer-suite verdicts, per-method wall-clock samples, and fixed-revision coverage
on three benchmark bugs in Apache Commons CLI.

The [equal-budget comparison](docs/protocol/final-budget-comparison.md) evaluates
the selector and baselines on the three Defects4J Cli pilot faults and six held-out
LittleProxy revisions using historical inputs and a recorded deadline replay.

The [DBSCAN outlier and parameter sensitivity study](docs/protocol/dbscan-outlier-sensitivity.md) compares matched outlier policies
and a 20-setting parameter grid at the established deadlines.

The [matched density clustering comparison](docs/protocol/density-clustering-comparison.md) runs DBSCAN, HDBSCAN, and OPTICS
with the same distances, risk inputs, and deadlines. It compares risk-guided outlier selection, exclusion, and random priorities,
alongside unclustered controls.

The [full-pool and local LLM comparison](docs/protocol/llm-clustering-comparison.md) pairs the same knapsack solver and deadlines with linear or Qwen scores. It reports failing outliers, a distance representation ablation, and recorded decision cost.

The [end-to-end regression study](docs/protocol/end-to-end-regression-study.md) measures feature extraction, selection, and live test execution on four independent Defects4J faults. It reports wall time, process-tree memory, and deadline detections for the same five budgets.

The reported findings apply to these cohorts and budget settings.

## Repository Structure

* `configs/`: versioned experiment configurations;
* `data/`: raw, external, intermediate, and processed datasets;
* `docs/protocol/`: research protocol and methodological decisions;
* `experiments/`: experiment definitions and manifests;
* `notebooks/`: exploratory analysis only;
* `scripts/`: reproducible data and experiment commands;
* `src/outlier_aware_rts/`: production implementation;
* `tests/`: unit, integration, and fixture-based tests;
* `results/`: aggregated research results;
* `artifacts/`: generated logs and temporary outputs excluded from Git.

## Environment

The reference development environment uses:

* Ubuntu 22.04 on WSL2;
* Docker Desktop with the WSL2 backend;
* Python 3.12;
* Java 11;
* `uv` for Python and dependency management.

Install the complete development environment with:

```bash
uv sync --all-groups
```

Run the automated tests with:

```bash
uv run pytest
```

Run code-quality checks with:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

## Data Policy

Large datasets, subject repositories, coverage matrices, execution logs, and generated experiment artifacts are not committed directly to Git. Their origin, version, checksum, and generation procedure will be recorded to preserve reproducibility.

Small deterministic fixtures required by automated tests may be stored under `tests/fixtures/`.

## Planned Evaluation

The proposed method will be compared with:

* random budget-constrained selection;
* historical-failure ranking;
* change-relevance ranking;
* greedy additional coverage;
* clustering without explicit outlier management;
* agglomerative clustering;
* HDBSCAN;
* semantic code representations and language-model baselines in later experiments.

The primary effectiveness metric is recall of recorded failing test classes. The studies also report deadline recall, budget adherence, outlier contribution, and execution and decision cost. APFD variants are supplementary when the available ordering and fault evidence support them.

## Reproduce the Thesis Results

The thesis reproduction package provides a checked-in numeric replay of the final
equal-budget comparison and DBSCAN outlier sensitivity study. The guide includes
commands to rebuild the tables and the three figures, verify the published counts,
and collect fresh Defects4J Cli and archived LittleProxy observations.
[English reproduction guide](docs/protocol/thesis-reproduction.md).
[Reference tables and figures](experiments/thesis-reproduction/tables.md).

## License

No public license has been assigned while the repository remains a private research project.
