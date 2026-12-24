# Experiment Results

This guide explains which test suites were used, how failures were counted,
and which comparisons the recorded evidence supports. Start with the
[project overview](../README.md) and use the
[reproduction guide](protocol/reproduction.md) to verify the numbers.

## Datasets and units

| Cohort | Cases | Reference failures | Use |
| --- | ---: | ---: | --- |
| Defects4J Commons CLI pilot | 3 | 4 classes | Controlled replay on `Cli-1`, `Cli-2` and `Cli-9` |
| Earlier LittleProxy failure cohort | 6 | 7 class instances | Replay using recorded CI outcomes and durations |
| LittleProxy holdout | 6 | 0 recorded | Replay for coverage, timing, and availability of evidence |
| Independent Defects4J live cohort | 4 | 4 classes | Fresh JVM execution on `Cli-10`, `Cli-13`, `Csv-1` and `Csv-2` |

The selection unit is a Java test class. A class that contains a triggering test
method contributes one failing class for that revision. Each case uses the
same time limits across methods. The five limits are 10%, 20%, 30%, 50%, and 80%
of the suite-time reference. Missing archive outcomes stay unknown. A cohort
with zero recorded failures has undefined failure recall.
[Data audit](protocol/dataset_feasibility_audit.md) ·
[Equal-budget comparison](protocol/final-budget-comparison.md) ·
[Independent live study](protocol/end-to-end-regression-study.md)

## Development and retrospective studies

| Stage | What was implemented or measured | Evidence |
| --- | --- | --- |
| LittleProxy data | Audited job-to-commit links and reconstructed per-class historical line coverage with JaCoCo. | [Chronology](protocol/littleproxy-chronology.md), [historical coverage](protocol/littleproxy-historical-coverage.md) |
| Coverage and duration estimates | Compared selection with coverage fill and evaluated single-job, median, and P90 estimates. In the six-job failure reassessment, P90 reduced overruns from 21 to 6 for standalone change relevance and from 13 to 5 for DBSCAN-assisted relevance across 30 trials per arm. The same failure was detected under both estimates. | [Coverage fill](protocol/littleproxy-cluster-coverage-fill.md), [more targets](protocol/littleproxy-multitarget.md), [P90 reassessment](protocol/littleproxy-failure-p90.md) |
| Ranking on failure-bearing LittleProxy builds | On the first four builds, both change-relevance rankings detected three failures at 80%. On the next six builds, both detected the same single failure. Dividing relevance by P90 lost that detection. The history fallback preserved it. | [First four builds](protocol/littleproxy-dbscan-relevance.md), [additional builds](protocol/littleproxy-relevance-new-failure-targets.md), [relevance per second](protocol/littleproxy-relevance-per-second.md), [history fallback](protocol/littleproxy-history-fallback.md) |
| Equal-budget Commons CLI replay | At 30%, native DBSCAN completed three failing classes and full-pool knapsack completed two. At 80%, they completed three and four, respectively, out of four. | [Comparison with baselines](protocol/final-budget-comparison.md), [reference plots and tables](../experiments/reproduction/tables.md) |
| Outlier handling and sensitivity | At the reference DBSCAN setting, 30% recall on the earlier Cli cohort was 3 / 4 with outliers eligible and 0 / 4 with outliers excluded. The replay crossed 20 parameter settings with five deadlines. | [Outlier eligibility and parameter grid](protocol/dbscan-outlier-sensitivity.md) |
| Matched clustering and model scoring | Compared DBSCAN, HDBSCAN, OPTICS, and the full pool with fixed budgets. The local Qwen comparison also varies the distance representation. All eight pool-and-scorer combinations detected 0 / 7 in the earlier LittleProxy failure cohort at the published execution deadlines. | [Density clusterers](protocol/density-clustering-comparison.md), [full-pool and Qwen comparison](protocol/llm-clustering-comparison.md) |

![Failing classes completed by the deadline on three Defects4J Commons CLI cases](../experiments/reproduction/figures/cli-equal-budgets.png)

The figure is from the earlier Commons CLI replay. The live results below use
four different faults and report new measurements.

## Live measurements on four independent faults

The full comparison records 200 trials on one two-CPU Ubuntu Codespace. The
reported totals use four clocks so the cost of making a decision is visible.

| Clock | Phases charged against the same deadline |
| --- | --- |
| Execution only | Run the selected classes in live JVMs. |
| Prepared features | Load historical features, make the selection, and run tests. This includes model startup and scoring when used. |
| From extraction | Extract historical features and charge every prepared-feature phase. |
| From checkout | Check out and build the subject, then charge extraction through execution. |

* **Prepared features.** At 80%, full-pool linear risk, HDBSCAN with linear risk,
  and coverage-only DBSCAN with linear risk each completed 3 of 4 failing classes.
  Combined-distance DBSCAN with linear risk completed 2 of 4.
* **Model scoring.** At 80%, full-pool Qwen and HDBSCAN with Qwen completed 4 of 4
  under the execution-only clock. Each fell to 0 of 4 when decision time was
  included. The median full-pool prepared-feature trial took 0.621 seconds with
  the linear score and 23.998 seconds with Qwen.
* **Total cost.** With extraction charged, all 200 trials overran their deadline.
  At 80%, median wall time from extraction was 24.134 seconds for full-pool linear
  risk and 49.998 seconds for full-pool Qwen. Median peak process-tree RSS over
  the four targets was 381.5 MiB and 814.2 MiB, respectively.

[Full tables and interpretation](protocol/end-to-end-regression-study.md) ·
[Registered plan](../experiments/end-to-end-regression-study/plan.json) ·
[Machine-readable summaries](../experiments/end-to-end-regression-study/reference-results.json)

## Trace a result to the recorded evidence

For `Csv-1`, the benchmark's official failing method is
`org.apache.commons.csv.CSVParserTest::testGetLineNumberWithCR`.
In the recorded live observations, the class appears under `features` with an
estimated duration of `0.294369` seconds. Its identifier also appears in
`noise_ids.dbscan`. In the linear DBSCAN trial at the 80% budget, `events` records
the failed class completing at `202598412` nanoseconds after test execution
began. The same trial records a passing class, `CSVPrinterTest`, which is also a
DBSCAN outlier. The failure and outlier records serve different purposes.

| Evidence | File and field |
| --- | --- |
| Candidate list and historical costs | `features` in the captured observations |
| Which clustering labeled a class as noise | `noise_ids` in the captured observations |
| Official reference fail and live verdict | `official_failing_methods` and `trials[].events` |
| Time budget and selected classes | `trials[].decision` |
| Detections, overruns, and memory by clock | `arms[].timelines` in the reference summary |

[Captured observations](../experiments/end-to-end-regression-study/observations.json.gz) ·
[Reference summary](../experiments/end-to-end-regression-study/reference-results.json) ·
[Deadline accounting code](../src/outlier_aware_rts/evaluation/deadline_accounting.py)

## Scope of the findings

Keeping outliers eligible helped in the initial Commons CLI replay. The
advantage varied with the project, deadline, and candidate pool. The independent
live study covers four faults, each evaluated under several budgets and methods.
Treat the paired comparisons as evidence about these cases. The timings
describe the reference machine, the registered workflow, and suites of
5–45 candidate classes.
