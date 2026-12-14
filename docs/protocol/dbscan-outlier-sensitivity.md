# DBSCAN Outlier Ablation and Parameter Sensitivity

## Objective

Measure how outlier eligibility and DBSCAN settings affect failure detection
under the five established deadlines. The analysis uses the recorded durations,
outcomes, and selection-time inputs from earlier experiments.
[Equal-budget comparison](./final-budget-comparison.md).

## Protocol

Each setting compares two candidate pools under the same native risk scores
and knapsack solver. Retention gives the cluster medoids and DBSCAN noise
points a place in the candidate pool. Deletion gives the solver just the
cluster medoids. The distance matrix, test-time estimates, actual replay times,
and deadline in seconds come from the frozen reference for each target.

The grid crosses `eps` values 0.10, 0.15, 0.20, 0.25, 0.30 with `min_samples`
values 2, 3, 4, 5. The reference setting uses `0.2` and
`3`. Epsilon determines neighborhood radius and
`min_samples` determines the neighborhood support for a core point,
including that point. The grid was specified for sensitivity analysis.
[Scikit-learn DBSCAN documentation](https://scikit-learn.org/stable/modules/generated/sklearn.cluster.DBSCAN.html).

The retained-outlier policy at the reference setting reproduced all 75 saved
native selections and their deadline outcomes across 15 targets. Each replay
credits only the classes whose recorded execution finishes within the budget.
A missing class observation makes the prefix unknown when the replay needs
that observation. A paired count uses targets with a known prefix under both
policies at the specified setting and budget.

## Cohorts

| Cohort | Targets | Recorded failing class instances | Reference noise / candidates | Failing instances classified as noise |
| --- | ---: | ---: | ---: | ---: |
| Defects4J Cli | 3 | 4 | 28 / 55 | 3 |
| LittleProxy earlier failure cohort | 6 | 7 | 12 / 90 | 0 |
| LittleProxy holdout | 6 | 0 | 12 / 90 | 0 |

The controlled Cli cases are `Cli-1`, `Cli-2`, and `Cli-9`.
The holdout contains the same six recent archived LittleProxy revisions from
the equal-budget report. The earlier LittleProxy cohort contains the six
previously studied failure-bearing jobs. Its selection was conditioned on a
recorded failure, so those results describe that retrospective cohort.
[LittleProxy failure-history experiment](littleproxy-history-fallback.md).

## Reference Setting

Failure cells give the number of failing class instances completed with
retention / deletion. A suffix gives the paired-target count when it is below
the cohort size. The holdout column gives known paired targets.

| Budget | Defects4J Cli | Earlier LittleProxy failure cohort | LittleProxy holdout paired targets |
| ---: | ---: | ---: | ---: |
| 10% | 0 / 0 | 0 / 0 | 6 / 6 |
| 20% | 2 / 0 | 0 / 0 | 6 / 6 |
| 30% | 3 / 0 | 0 / 0 | 6 / 6 |
| 50% | 3 / 0 | 0 / 0 | 6 / 6 |
| 80% | 3 / 0 | 0 / 0 | 6 / 6 |

At the 30% deadline, the native selector with outlier retention completed
3 of the 4 failing Cli classes across
3 bugs. The medoid-only policy completed
0 across 0 bugs.
At 30%, retention and deletion completed 0 and 0 recorded failing class instances across 6 paired jobs in the earlier LittleProxy cohort.

| Cli case | Candidate classes | Reference noise classes | Failing classes in the noise set |
| --- | ---: | ---: | ---: |
| `Cli-1` | 16 | 8 | 1 |
| `Cli-2` | 17 | 10 | 1 |
| `Cli-9` | 22 | 10 | 1 |

The holdout had zero recorded failures across six revisions. Its replay counts
describe availability of evidence for the frozen test orders. Failure recall
is undefined for this cohort.

## Parameter Sensitivity

The following 30% grids show completed failing classes with retention /
deletion. For each cohort and budget the cells use the common set of targets
with known paired prefixes at every setting.

### Defects4J Cli at 30%

Each cell shares 3 evaluable targets.

| eps | min_samples 2 | min_samples 3 | min_samples 4 | min_samples 5 |
| ---: | ---: | ---: | ---: | ---: |
| 0.10 | 1 / 0 | 1 / 0 | 1 / 0 | 2 / 0 |
| 0.15 | 1 / 0 | 1 / 0 | 1 / 0 | 1 / 0 |
| 0.20 | 2 / 0 | 3 / 0 | 2 / 0 | 2 / 0 |
| 0.25 | 2 / 0 | 3 / 0 | 3 / 0 | 3 / 0 |
| 0.30 | 2 / 1 | 3 / 0 | 3 / 0 | 3 / 0 |

### Earlier LittleProxy Failure Cohort at 30%

Each cell shares 6 evaluable targets.

| eps | min_samples 2 | min_samples 3 | min_samples 4 | min_samples 5 |
| ---: | ---: | ---: | ---: | ---: |
| 0.10 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| 0.15 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| 0.20 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| 0.25 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| 0.30 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

The ranges below summarize the 20 settings on the same evaluable targets
within each cohort and deadline. The reference setting remains the point
of comparison for the ablation.

| Cohort | Budget | Common targets | Retention range | Deletion range |
| --- | ---: | ---: | ---: | ---: |
| Defects4J Cli | 10% | 3 | 0–1 | 0–1 |
| Defects4J Cli | 20% | 3 | 1–3 | 0–1 |
| Defects4J Cli | 30% | 3 | 1–3 | 0–1 |
| Defects4J Cli | 50% | 3 | 1–3 | 0–1 |
| Defects4J Cli | 80% | 3 | 2–4 | 0–1 |
| LittleProxy earlier failure cohort | 10% | 6 | 0 | 0 |
| LittleProxy earlier failure cohort | 20% | 6 | 0 | 0 |
| LittleProxy earlier failure cohort | 30% | 6 | 0 | 0 |
| LittleProxy earlier failure cohort | 50% | 6 | 0 | 0 |
| LittleProxy earlier failure cohort | 80% | 6 | 0 | 0 |
| LittleProxy holdout | 10% | 6 | 0 | 0 |
| LittleProxy holdout | 20% | 6 | 0 | 0 |
| LittleProxy holdout | 30% | 6 | 0 | 0 |
| LittleProxy holdout | 50% | 6 | 0 | 0 |
| LittleProxy holdout | 80% | 6 | 0 | 0 |

The case and budget observations describe these cohorts. The earlier
LittleProxy jobs share project history and their failures are counted as
class instances within jobs.

## Reproduction

Prepare the previous comparison outputs, LittleProxy historical coverage,
manifest, and P90 reference directory. The archive input uses the same
verified LittleProxy member as the equal-budget comparison.
[Input and replay preparation](./final-budget-comparison.md).

```bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-13866780/per-test-coverage/inputs"

uv sync --locked --all-groups
uv run --no-sync python -m scripts.run_dbscan_outlier_sensitivity \
  --defects4j-run data/interim/defects4j/cli-budget-v1 \
  --littleproxy-holdout results/runs/littleproxy-holdout-v1 \
  --littleproxy-reference results/runs/littleproxy-relevance-per-second-v1 \
  --coverage data/processed/rtptorrent/1.1/job-13866780/per-test-line-coverage-v1 \
  --manifest "$inputs/test-classes.csv" \
  --rtptorrent data/external/rtptorrent/1.1/rtp-torrent-v11.zip \
  --output-directory results/runs/dbscan-outlier-sensitivity-v1
```

The run writes frozen selections and deadline evaluations in the output
directory. Its summary SHA-256 is `1fa93a622adcea24668f07e8a19d025f341a8b2d1aa879a15d94a0a526302e0b`. The checked-in
plan and CSV contain the grid and paired metric totals.
[Study plan](../../experiments/dbscan-outlier-sensitivity/plan.json).
[Reference metrics](../../experiments/dbscan-outlier-sensitivity/reference-results.csv).
