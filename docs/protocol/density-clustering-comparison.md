# Matched Comparison of Density Clusterers

The thesis proposal treats DBSCAN as the initial clustering choice and asks
whether risk-guided retention of outliers helps under a shared time budget.
This study runs the same selection pipeline with DBSCAN, HDBSCAN, and OPTICS.
It addresses the proposal's questions on outlier handling and equal-budget
comparison using the recorded Defects4J Cli and LittleProxy observations.

## Fixed conditions

Each target uses the candidate roster, historical coverage and metadata,
combined distance, risk scores, estimated costs, and seconds per deadline
from the frozen replay. Every non-noise cluster supplies one medoid measured
with the same distance and tie rule. The same knapsack solver combines medoids
and outliers under a single estimated-time limit. Target verdicts and actual
durations enter after the plans are frozen.
[Reference evidence and prior study](thesis-reproduction.md).

| Clusterer | Fixed configuration |
| --- | --- |
| DBSCAN | Epsilon 0.20 and minimum samples 3 |
| HDBSCAN | Minimum cluster size 3, minimum samples 3, excess-of-mass clusters |
| OPTICS | Minimum cluster size 3, minimum samples 3, Xi 0.05 |

The configurations were fixed before this replay. HDBSCAN and OPTICS operate
on the same finite precomputed distances and label noise with -1.
[HDBSCAN API](https://scikit-learn.org/stable/modules/generated/sklearn.cluster.HDBSCAN.html).
[OPTICS API](https://scikit-learn.org/stable/modules/generated/sklearn.cluster.OPTICS.html).

For each partition, the risk-guided policy admits medoids and outliers. The
exclusion control admits only medoids. The random-outlier control keeps the
same nominees and medoid risks, assigns seeded uniform priorities to outliers,
and applies the same knapsack. A test receives the same random score across
clusterers at a target when both label it as noise. This control randomizes
outlier priority under cost constraints. It can change budget utilization.
Each stochastic arm uses 30 fixed seeds. The unclustered controls use
intrinsic risk with knapsack, failure-history ranking, and seeded random
order under the same limit.

## Outcomes

Recall divides selected or completed failing classes by recorded failing
classes in the reference suite. Selection recall uses the estimated-time
subset. Deadline recall uses the prefix that finishes in recorded time.
A missing outcome makes a required prefix unknown. Counts and recall use
known observations only, and recall is undefined when the failure denominator
is zero. Trials from repeated seeds share the same targets.

### Failing classes completed on common targets

Cells show detected / recorded failing classes on targets with known
risk-guided deadlines for all three clusterers. All three Cli and all six
failure-cohort LittleProxy targets contribute at each budget.

| Cohort | Clusterer | 10% | 20% | 30% | 50% | 80% |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Defects4J Cli | DBSCAN | 0 / 4 | 2 / 4 | 3 / 4 | 3 / 4 | 3 / 4 |
| Defects4J Cli | HDBSCAN | 0 / 4 | 2 / 4 | 2 / 4 | 2 / 4 | 2 / 4 |
| Defects4J Cli | OPTICS | 0 / 4 | 1 / 4 | 1 / 4 | 1 / 4 | 2 / 4 |
| LittleProxy failure cohort | DBSCAN | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | HDBSCAN | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | OPTICS | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |

The six held-out LittleProxy targets have known risk-guided
prefixes in all three families at these budgets and zero recorded failures.
Random-priority and unclustered arms can encounter unavailable holdout verdicts.
The failure-bearing LittleProxy cohort was selected retrospectively.

### Selection, deadline recall, and recorded cost

Mean seconds cover the entire selected subset on trials with complete
recorded durations. The values measure test execution time.
The full output records known full runtimes and overruns for each budget.

| Cohort | Budget | Method | Selected recall | Deadline recall | Mean recorded seconds | Known runtimes / trials |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Defects4J Cli | 30% | DBSCAN | 75.0% | 75.0% | 0.61 | 3 / 3 |
| Defects4J Cli | 30% | HDBSCAN | 50.0% | 50.0% | 0.36 | 3 / 3 |
| Defects4J Cli | 30% | OPTICS | 25.0% | 25.0% | 0.42 | 3 / 3 |
| Defects4J Cli | 30% | Unclustered risk | 50.0% | 50.0% | 0.74 | 3 / 3 |
| Defects4J Cli | 30% | Failure history | 50.0% | 50.0% | 0.73 | 3 / 3 |
| Defects4J Cli | 30% | Unclustered random | 27.5% | 27.5% | 0.79 | 90 / 90 |
| Defects4J Cli | 80% | DBSCAN | 75.0% | 75.0% | 0.96 | 3 / 3 |
| Defects4J Cli | 80% | HDBSCAN | 50.0% | 50.0% | 0.46 | 3 / 3 |
| Defects4J Cli | 80% | OPTICS | 50.0% | 50.0% | 0.71 | 3 / 3 |
| Defects4J Cli | 80% | Unclustered risk | 100.0% | 100.0% | 1.65 | 3 / 3 |
| Defects4J Cli | 80% | Failure history | 100.0% | 100.0% | 2.20 | 3 / 3 |
| Defects4J Cli | 80% | Unclustered random | 73.3% | 73.3% | 2.18 | 90 / 90 |
| LittleProxy failure cohort | 30% | DBSCAN | 0.0% | 0.0% | 3.50 | 6 / 6 |
| LittleProxy failure cohort | 30% | HDBSCAN | 0.0% | 0.0% | 6.50 | 6 / 6 |
| LittleProxy failure cohort | 30% | OPTICS | 0.0% | 0.0% | 6.50 | 6 / 6 |
| LittleProxy failure cohort | 30% | Unclustered risk | 0.0% | 0.0% | 7.79 | 6 / 6 |
| LittleProxy failure cohort | 30% | Failure history | 14.3% | 0.0% | 51.44 | 6 / 6 |
| LittleProxy failure cohort | 30% | Unclustered random | 9.0% | 8.6% | 40.94 | 180 / 180 |
| LittleProxy failure cohort | 80% | DBSCAN | 0.0% | 0.0% | 3.50 | 6 / 6 |
| LittleProxy failure cohort | 80% | HDBSCAN | 0.0% | 0.0% | 19.78 | 6 / 6 |
| LittleProxy failure cohort | 80% | OPTICS | 0.0% | 0.0% | 19.78 | 6 / 6 |
| LittleProxy failure cohort | 80% | Unclustered risk | 0.0% | 0.0% | 20.20 | 6 / 6 |
| LittleProxy failure cohort | 80% | Failure history | 0.0% | 0.0% | 117.67 | 6 / 6 |
| LittleProxy failure cohort | 80% | Unclustered random | 30.5% | 27.1% | 116.13 | 180 / 180 |

### Paired outlier controls

Deadline recall is paired by target and, for the randomized control, by
draw. The risk-guided value uses the same known pairs as the randomized
control. The exclusion column uses its own deterministic known pairs.

| Cohort | Budget | Clusterer | Risk-guided | Exclude | Random priority | Known random pairs / attempted |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Defects4J Cli | 30% | DBSCAN | 75.0% | 0.0% | 37.5% | 90 / 90 |
| Defects4J Cli | 30% | HDBSCAN | 50.0% | 0.0% | 25.8% | 90 / 90 |
| Defects4J Cli | 30% | OPTICS | 25.0% | 0.0% | 37.5% | 90 / 90 |
| Defects4J Cli | 80% | DBSCAN | 75.0% | 0.0% | 75.0% | 90 / 90 |
| Defects4J Cli | 80% | HDBSCAN | 50.0% | 0.0% | 47.5% | 90 / 90 |
| Defects4J Cli | 80% | OPTICS | 50.0% | 0.0% | 50.0% | 90 / 90 |
| LittleProxy failure cohort | 30% | DBSCAN | 0.0% | 0.0% | 0.0% | 180 / 180 |
| LittleProxy failure cohort | 30% | HDBSCAN | 0.0% | 0.0% | 0.0% | 180 / 180 |
| LittleProxy failure cohort | 30% | OPTICS | 0.0% | 0.0% | 0.0% | 180 / 180 |
| LittleProxy failure cohort | 80% | DBSCAN | 0.0% | 0.0% | 0.0% | 180 / 180 |
| LittleProxy failure cohort | 80% | HDBSCAN | 0.0% | 0.0% | 21.9% | 180 / 180 |
| LittleProxy failure cohort | 80% | OPTICS | 0.0% | 0.0% | 0.0% | 180 / 180 |

### Partition diagnostics

Counts are summed across targets in each cohort. A test class can appear
on more than one revision.

| Cohort | Clusterer | Candidate classes | Clusters | Outliers | Recorded failing outliers |
| --- | --- | ---: | ---: | ---: | ---: |
| Defects4J Cli | DBSCAN | 55 | 3 | 28 | 3 |
| Defects4J Cli | HDBSCAN | 55 | 4 | 21 | 2 |
| Defects4J Cli | OPTICS | 55 | 5 | 17 | 2 |
| LittleProxy failure cohort | DBSCAN | 90 | 6 | 12 | 0 |
| LittleProxy failure cohort | HDBSCAN | 90 | 2 | 81 | 6 |
| LittleProxy failure cohort | OPTICS | 90 | 7 | 6 | 0 |
| LittleProxy holdout | DBSCAN | 90 | 6 | 12 | 0 |
| LittleProxy holdout | HDBSCAN | 90 | 0 | 90 | 0 |
| LittleProxy holdout | OPTICS | 90 | 6 | 12 | 0 |

## Findings and scope

Risk-guided DBSCAN led the three clusterers on Cli at the 30% deadline.
Excluding outliers removed all detections at that deadline for each family.
Random-priority OPTICS detected more than risk-guided OPTICS at that budget.
At 80%, unclustered risk and failure history both completed all four Cli
failures. The results support keeping the clustering choice and the
outlier policy as separate experimental factors.

At 80% on the earlier LittleProxy cohort, HDBSCAN with random priorities completed
46 failing-class instances across 30 draws and six targets
(21.9% of 210 recorded failure
instances across those draws). Unclustered random selection reached 27.1%. All three risk-guided clusterers completed zero.
HDBSCAN labeled 6 of the seven recorded failing instances as
outliers. DBSCAN labeled 0 and OPTICS labeled 0.
The mean full recorded HDBSCAN time at 80% was 117.10 seconds with
random priorities and 19.78 seconds with
risk guidance. The same ceiling permitted different execution costs.

These are results for three Cli faults and the available archived LittleProxy
targets under prespecified settings. A ranking that generalizes across projects
requires additional failure-bearing targets and validation of the settings.
End-to-end cost and feasibility of additional datasets are separate proposal
evaluations. APFD variants remain supplementary measures for designs
with the required ordering and failure evidence.

## Reproduction

```bash
uv sync --locked --all-groups
uv run --no-sync python -m scripts.run_density_clustering_comparison \
  --verify-published --output-directory results/runs/density-clustering-comparison
```

The replay verifies 75 existing DBSCAN selections and scores 9,600
selections, including random draws. It writes the summary and compressed
per-trial selections and outcomes in the output directory.
[Experiment plan](../../experiments/density-clustering-comparison/plan.json).
[Reference results](../../experiments/density-clustering-comparison/reference-results.json).
