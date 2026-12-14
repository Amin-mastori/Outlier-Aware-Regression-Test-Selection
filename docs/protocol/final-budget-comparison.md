# Equal-Budget Comparison on Defects4J Cli and LittleProxy

## Objective

Compare the existing selector and baselines on the three controlled Commons CLI
faults from the pilot and a new set of archived LittleProxy revisions. One
candidate represents a Java test class in both datasets.
[Cli feasibility pilot](defects4j-cli-pilot.md).

## Evaluation Policy

Each method receives 10%, 20%, 30%, 50%, or 80% of the same suite-time reference
within a target. Cli uses the sum of its historical cost estimates. LittleProxy
uses the previous 152.193-second reference. The DBSCAN and distance settings and
the 30 random seeds follow the repository's existing settings. Both selectors
and baselines use the same candidate roster per target.
[Frozen execution plan](../../experiments/final-budget-comparison/plan.json).

The runners save the selections before scoring with target outcomes. The
deadline replay walks each saved order and counts a failing class when it
finishes within the deadline. The replay stops at the first class whose finish
would exceed the deadline. A missing class outcome encountered before that
point makes the prefix unknown.

## Defects4J Cli

For each case, the runner collects line coverage and three timing samples per
available class on the raw first parent of the buggy revision. The historical
checkout uses the benchmark build adapters. JaCoCo coverage comes from the
historical production classes, and the change signal comes from the
parent-to-buggy Git diff over production paths. Class costs use the higher P90
sample. A class without history receives the higher P90 of the known class
estimates and an empty coverage row.

The target candidate roster comes from the Defects4J benchmark checkout. That
roster includes tests supplied by the benchmark. The runner verifies the full
target suite's trigger list and the counts and failures from independent
JUnit class runs. Recorded durations are JVM command wall-clock seconds.
This run uses Defects4J 3.0.1, Java 11, JUnit 4.13.2, and JaCoCo 0.8.13.
[Defects4J release](https://github.com/rjust/defects4j/tree/v3.0.1).

| Case | Historical parent | Candidates | With history | Without history | Failing classes |
| --- | --- | ---: | ---: | ---: | ---: |
| `Cli-1` | `f5577336f875` | 16 | 15 | 1 | 1 |
| `Cli-2` | `8f46f467a33a` | 17 | 15 | 2 | 1 |
| `Cli-9` | `4f407378c93b` | 22 | 22 | 0 | 2 |

Each cell shows failing classes completed by the deadline, followed by bugs
reached in parentheses. Across the three cases there are four failing classes.
Random cells average the totals over 30 seeds.

| Method | 10% | 20% | 30% | 50% | 80% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native DBSCAN | 0 (0) | 2 (2) | 3 (3) | 3 (3) | 3 (3) |
| DBSCAN relevance with history fallback | 0 (0) | 0 (0) | 1 (1) | 1 (1) | 3 (2) |
| Relevance with history fallback | 0 (0) | 0 (0) | 1 (1) | 1 (1) | 2 (1) |
| DBSCAN change relevance | 0 (0) | 0 (0) | 1 (1) | 1 (1) | 3 (2) |
| Change relevance | 0 (0) | 0 (0) | 1 (1) | 1 (1) | 2 (1) |
| DBSCAN relevance per second | 0 (0) | 0 (0) | 1 (1) | 1 (1) | 3 (2) |
| Relevance per second | 0 (0) | 0 (0) | 1 (1) | 1 (1) | 2 (1) |
| DBSCAN with coverage fill | 0 (0) | 2 (2) | 3 (3) | 3 (3) | 3 (3) |
| DBSCAN with neutral fallback | 0 (0) | 2 (2) | 3 (3) | 3 (3) | 3 (3) |
| DBSCAN medoids | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 0 (0) |
| Agglomerative medoids | 0 (0) | 1 (1) | 1 (1) | 2 (2) | 2 (2) |
| HDBSCAN medoids and noise | 0 (0) | 2 (2) | 2 (2) | 2 (2) | 2 (2) |
| Full-pool knapsack | 0 (0) | 1 (1) | 2 (2) | 3 (3) | 4 (3) |
| Failure-history ranking | 0 (0) | 2 (2) | 2 (2) | 3 (3) | 4 (3) |
| Greedy additional coverage | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 0 (0) |
| Random | 0.47 (0.47) | 0.90 (0.87) | 1.10 (1.03) | 1.80 (1.67) | 2.93 (2.43) |

At 30%, native DBSCAN completes three failing classes across all three bugs.
Both change-relevance rankings with history fallback complete one failing class.
At 80%, the DBSCAN ranking with history fallback completes three failing classes
across two bugs and its standalone ranking completes two across one bug. The
full-pool knapsack completes all four at 80%.

## LittleProxy Holdout

The holdout contains the six latest eligible revisions along the archived
first-parent history, strictly after the coverage source. The policy excludes
commit identifiers from the earlier LittleProxy experiment manifests and
requires an unambiguous archive job-to-commit mapping and at least one executed
class in the job. At a revision with multiple eligible jobs, the policy uses
the lowest job identifier. The source coverage, candidate manifest, and five
historical timing and failure jobs come from the earlier P90 experiment.
Git ancestry supplies the ordering evidence for the archived replay.
[RTPTorrent 1.1](https://zenodo.org/records/4046180).
[LittleProxy history fallback](littleproxy-history-fallback.md).

| Archive job | Target revision | Candidates with outcomes | Recorded executed classes | Failing classes |
| --- | --- | ---: | ---: | ---: |
| 133622851 | `d3cda75657fa` | 14 / 15 | 38 | 0 |
| 130056657 | `070ceaa4c7b4` | 14 / 15 | 38 | 0 |
| 123234342 | `3667e7dab532` | 14 / 15 | 38 | 0 |
| 123233417 | `67065592b267` | 14 / 15 | 38 | 0 |
| 122135721 | `8064e101ebe6` | 14 / 15 | 38 | 0 |
| 118713821 | `b599ba994fe8` | 14 / 15 | 38 | 0 |

The 228 executed-class records contain zero recorded failures. This
sample supports a check of deadline replay and outcome availability, and
failure recall is undefined on it. Each cell below shows the number of replay
prefixes with known outcomes out of the number attempted.

| Method | 10% | 20% | 30% | 50% | 80% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native DBSCAN | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 6 |
| DBSCAN relevance with history fallback | 3 / 6 | 2 / 6 | 2 / 6 | 2 / 6 | 3 / 6 |
| Relevance with history fallback | 5 / 6 | 5 / 6 | 2 / 6 | 5 / 6 | 6 / 6 |
| DBSCAN change relevance | 3 / 6 | 2 / 6 | 2 / 6 | 2 / 6 | 3 / 6 |
| Change relevance | 5 / 6 | 5 / 6 | 2 / 6 | 5 / 6 | 3 / 6 |
| DBSCAN relevance per second | 3 / 6 | 0 / 6 | 3 / 6 | 0 / 6 | 0 / 6 |
| Relevance per second | 5 / 6 | 3 / 6 | 3 / 6 | 3 / 6 | 0 / 6 |
| DBSCAN with coverage fill | 3 / 6 | 3 / 6 | 3 / 6 | 3 / 6 | 3 / 6 |
| DBSCAN with neutral fallback | 3 / 6 | 3 / 6 | 3 / 6 | 3 / 6 | 3 / 6 |
| DBSCAN medoids | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 6 |
| Agglomerative medoids | 3 / 6 | 3 / 6 | 3 / 6 | 3 / 6 | 3 / 6 |
| HDBSCAN medoids and noise | 5 / 6 | 3 / 6 | 3 / 6 | 3 / 6 | 3 / 6 |
| Full-pool knapsack | 5 / 6 | 3 / 6 | 3 / 6 | 3 / 6 | 3 / 6 |
| Failure-history ranking | 5 / 6 | 6 / 6 | 0 / 6 | 6 / 6 | 0 / 6 |
| Greedy additional coverage | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 6 |
| Random | 45 / 180 | 48 / 180 | 24 / 180 | 30 / 180 | 30 / 180 |

The historical candidate `org.littleshoot.proxy.impl.NetworkUtilsTest` has an absent outcome in each of the six holdouts. A scan of the other archived descendants of the coverage source found zero additional unused jobs with a recorded failure and an unambiguous commit mapping.

## Reproduction

The reference implementation is `0f84321a7d6e2a7a33006da971498c49fed067b5`. The plan digest is
`616985c6f83a5b812033673fc87df76373c9c22ad1f1f318e6d8410ee9c071e4`.
[Reference results](../../experiments/final-budget-comparison/reference-results.json).

Initialize [Defects4J 3.0.1](https://github.com/rjust/defects4j/tree/v3.0.1),
set Java 11 in `JAVA_HOME` and on `PATH`, and put the pinned Maven
JARs in the `junit/` and `jacoco/` subdirectories of
`data/external/final-budget-comparison`. The plan records their filenames
and SHA-256 digests.

```bash
uv sync --locked --all-groups
tools=data/external/final-budget-comparison
d4j="$HOME/.cache/defects4j/v3.0.1/framework/bin/defects4j"

uv run --no-sync python -m scripts.run_defects4j_cli_comparison \
  --defects4j "$d4j" --java-tools "$tools" \
  --output-directory data/interim/defects4j/cli-budget-v1
```

Prepare the saved coverage and duration inputs with the earlier LittleProxy
history run. The archive input can be RTPTorrent 1.1 or a ZIP containing its
LittleProxy observations and job-to-commit mapping with their original contents
and member paths. Both member hashes are checked.
[LittleProxy input preparation](littleproxy-history-fallback.md).

```bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-13866780/per-test-coverage/inputs"

uv run --no-sync python -m scripts.run_littleproxy_holdout_comparison \
  --archive data/external/rtptorrent/1.1/rtp-torrent-v11.zip \
  --repository "$root/repositories/adamfisk-littleproxy.git" \
  --coverage data/processed/rtptorrent/1.1/job-13866780/per-test-line-coverage-v1 \
  --manifest "$inputs/test-classes.csv" \
  --reference-directory results/runs/littleproxy-relevance-per-second-v1 \
  --output-directory results/runs/littleproxy-holdout-v1
```

Each output directory contains the frozen plans and recorded deadline replays.
Cli timing samples and their selection digests may vary across environments.
