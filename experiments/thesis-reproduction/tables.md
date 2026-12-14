# Thesis Reference Tables

The unit is a failing Java test-class instance observed within its deadline.
The charts and tables are generated from the same replay results.

## Cohorts

| Cohort | Targets | Recorded failing class instances |
| --- | ---: | ---: |
| Defects4J Cli | 3 | 4 |
| LittleProxy earlier failure cohort | 6 | 7 |
| LittleProxy holdout | 6 | 0 |

## Equal-budget failure detection in Defects4J Cli

The random baseline reports the mean over 30 draws.

| Method | 10% | 20% | 30% | 50% | 80% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native DBSCAN | 0 | 2 | 3 | 3 | 3 |
| DBSCAN with relevance and history | 0 | 0 | 1 | 1 | 3 |
| Relevance and history | 0 | 0 | 1 | 1 | 2 |
| Full-pool knapsack | 0 | 1 | 2 | 3 | 4 |
| Random, mean of 30 draws | 0.47 | 0.9 | 1.1 | 1.8 | 2.93 |

[Equal-budget figure](figures/cli-equal-budgets.png).

## Outlier ablation at the reference settings

Failure counts give retention / exclusion. The holdout column gives the
number of paired target replays with known outcomes.

| Budget | Defects4J Cli | Earlier LittleProxy failure cohort | LittleProxy holdout known pairs |
| ---: | ---: | ---: | ---: |
| 10% | 0 / 0 | 0 / 0 | 6 / 6 |
| 20% | 2 / 0 | 0 / 0 | 6 / 6 |
| 30% | 3 / 0 | 0 / 0 | 6 / 6 |
| 50% | 3 / 0 | 0 / 0 | 6 / 6 |
| 80% | 3 / 0 | 0 / 0 | 6 / 6 |

[Outlier ablation figure](figures/cli-outlier-ablation.png).

## DBSCAN sensitivity at the 30% Cli deadline

Cells give retention / exclusion on the targets with known paired outcomes
under every setting.

| Epsilon | min_samples 2 | min_samples 3 | min_samples 4 | min_samples 5 |
| ---: | ---: | ---: | ---: | ---: |
| 0.10 | 1 / 0 | 1 / 0 | 1 / 0 | 2 / 0 |
| 0.15 | 1 / 0 | 1 / 0 | 1 / 0 | 1 / 0 |
| 0.20 | 2 / 0 | 3 / 0 | 2 / 0 | 2 / 0 |
| 0.25 | 2 / 0 | 3 / 0 | 3 / 0 | 3 / 0 |
| 0.30 | 2 / 1 | 3 / 0 | 3 / 0 | 3 / 0 |

[Parameter sensitivity figure](figures/cli-dbscan-sensitivity.png).
