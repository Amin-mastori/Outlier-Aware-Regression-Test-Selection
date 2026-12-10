# LittleProxy Multi-Target Budget Comparison

## Objective

Repeat the [historical duration experiment](littleproxy-historical-duration.md)
on additional LittleProxy revisions. Evaluate the original DBSCAN selector,
the cluster coverage fill variant, and the same baselines under shared
execution deadlines. Compare the single-job, median, and P90 cost estimates
with the same tests and policies at each deadline.

## Target cohort

Use all first-parent revisions after development target
`6d8cdcd7a32c9a7ed51c13140201fbe9018d9aa9` through the archived master tip
`70edbe1c502d79449fb5ceb9d00cca6a0759d56f`. A revision qualifies when an
archived job maps to it in RTPTorrent, its TravisTorrent original and trigger
revisions agree, and it matches the development profile's matrix size and
ordinal. Break ties by the lowest numeric build ID, then job ID. Target
eligibility uses job identities and archive membership. Verdicts and durations
are first read in the evaluation phase, after all selections are frozen.

Reuse the 38-class roster, coverage from job `131004893`, failure history,
and five historical runtime observations per class from the development
experiment. The job identities and provenance remain fixed across the cohort.
Each target supplies the paths changed against its first parent. The source
and all duration observations precede every target in Git history. Original
CI completion order and equivalence of Travis environments remain unverified.

## Comparisons

Every target, method, and cost estimator uses the 15.2193, 30.4386, 45.6579,
76.0965, and 121.7544 second caps. The same 30 random seeds are reused within
each target, budget, and policy comparison. Report both failure recall within
the recorded-time deadline and historical line coverage. Average random
seeds within each target before averaging across targets, and report how
many targets contribute. Failure recall is undefined on failure-free
targets or when the recorded prefix cannot be computed. Report overruns
among selections with complete recorded durations, and count unavailable
outcomes separately. These outcomes simulate sequential test execution
using archived durations.

## Reproduction

Run the [historical duration experiment](littleproxy-historical-duration.md)
through creation of `profile.json`, then run these commands from the repository
root.

~~~bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-131004893/per-test-coverage/inputs"
archive=data/external/rtptorrent/1.1/rtp-torrent-v11.zip
snapshot=data/external/travistorrent/internet-archive-2017-02-08/travistorrent_8_2_2017.csv.gz
run=results/runs/littleproxy-multitarget-v1

uv run --no-sync python -m scripts.run_littleproxy_multitarget freeze \
  --repository "$root/repositories/adamfisk-littleproxy.git" \
  --coverage data/processed/rtptorrent/1.1/job-131004893/per-test-line-coverage-v1 \
  --manifest "$inputs/test-classes.csv" --provenance "$inputs/provenance.json" \
  --duration-profile results/runs/littleproxy-duration-profile-v1/profile.json \
  --rtptorrent "$archive" --travistorrent "$snapshot" --output-directory "$run"

uv run --no-sync python -m scripts.run_littleproxy_multitarget evaluate \
  --rtptorrent "$archive" --output-directory "$run"
~~~

The freeze command writes `cohort.json` after producing the per-target plans.
The evaluate command verifies all corresponding plan hashes before opening
target outcomes and writes full comparison JSON per target and cost policy,
alongside a compact `summary.json`.

## Results

Four of the 26 post-development first-parent revisions qualified. The 12
frozen plans contained 2,400 selections. Every plan used the original
candidate roster and matched the development experiment's method, seed,
and absolute budget keys.

| Revision | Travis job / build | Changed production Java files | Executed classes | Failed classes |
| --- | --- | ---: | ---: | ---: |
| `3c08545` | `133632897` / `133632896` | 0 (README only) | 38 | 0 |
| `8518e4a` | `135941637` / `135941636` | 1 | 38 | 0 |
| `e975eac` | `149073603` / `149073602` | 0 (README only) | 38 | 0 |
| `6c4e2b4` | `150456526` / `150456525` | 2 | 38 | 0 |

Each target also had two fully skipped classes outside the 38 executed
classes. All 2,400 selections had complete recorded times and evaluable
prefixes. Failure recall is undefined for all four targets, so this cohort
provides no replication of the failure-detection outcome.

### Historical line coverage

The denominator is the same 1,988 historical lines for every target. The
table uses single-job cost estimates and reports the mean across targets for
each method and cap. Random runs are averaged within each target first.

| Method | 10% | 20% | 30% | 50% | 80% |
| --- | ---: | ---: | ---: | ---: | ---: |
| DBSCAN selector | 29.53% | 29.53% | 29.53% | 29.53% | 29.53% |
| DBSCAN with cluster coverage fill | 74.45% | 76.51% | 79.53% | 81.49% | 81.89% |
| DBSCAN neutral-risk diagnostic | 59.73% | 59.73% | 59.73% | 59.73% | 59.73% |
| Greedy additional coverage | 75.55% | 76.86% | 79.93% | 81.84% | 82.24% |
| Full-pool knapsack | 71.49% | 75.55% | 75.93% | 76.51% | 80.03% |
| Change-relevance ranking | 70.36% | 71.38% | 75.72% | 77.46% | 78.95% |
| Failure-history ranking | 69.32% | 70.67% | 75.65% | 77.41% | 79.23% |
| DBSCAN medoids only | 58.35% | 58.35% | 58.35% | 58.35% | 58.35% |
| Agglomerative medoids | 61.14% | 61.14% | 61.14% | 61.14% | 61.14% |
| HDBSCAN medoids and noise | 70.74% | 71.37% | 73.20% | 74.71% | 74.76% |
| Random | 71.00% | 72.81% | 74.82% | 77.49% | 80.97% |

The next table compares cost policies at the 30% cap.

| Cost policy | DBSCAN selector | DBSCAN with cluster coverage fill | Greedy additional coverage | Random |
| --- | ---: | ---: | ---: | ---: |
| Single job | 29.53% | 79.53% | 79.93% | 74.82% |
| Five-job median | 29.53% | 79.63% | 79.98% | 74.93% |
| Five-job P90 | 29.53% | 79.11% | 79.83% | 74.37% |

Cluster coverage fill improved coverage over the original selector in all
60 target × cap × cost-policy comparisons. It tied greedy additional
coverage in 14 of those comparisons and fell below it in 46. The selector
without fill chose an empty subset on the two README-only revisions, where
the historical risk inputs supplied no ranking signal. The other two targets
changed one or two production Java files. Coverage comes from the fixed source
revision and does not measure new target lines.

### Duration estimates and recorded overruns

The error is the mean absolute deviation of the estimated class duration
from its recorded target duration. The class totals contain 38 matched
durations per target. Each overrun denominator includes the same 800
selections, 600 of which are random subsets.

| Cost policy | Mean absolute error per class | Underestimated class durations | Full-list overruns |
| --- | ---: | ---: | ---: |
| Single job | 0.375 s | 106 / 152 | 353 / 800 |
| Five-job median | 0.227 s | 83 / 152 | 456 / 800 |
| Five-job P90 | 0.457 s | 20 / 152 | 0 / 800 |

| Revision | Single-job overruns | Median overruns | P90 overruns |
| --- | ---: | ---: | ---: |
| `3c08545` | 113 / 200 | 151 / 200 | 0 / 200 |
| `8518e4a` | 92 / 200 | 105 / 200 | 0 / 200 |
| `e975eac` | 104 / 200 | 125 / 200 | 0 / 200 |
| `6c4e2b4` | 44 / 200 | 75 / 200 | 0 / 200 |

Median had the lowest mean absolute error in all four targets, as in the
development comparison. In this cohort, it produced more full-list overruns
than single-job costs on every target. P90 yielded the fewest underestimates
and no overruns at any cap, with a higher mean absolute error. These
observations are from a single project, a shared historical source, and four
nearby failure-free revisions.

The [frozen cohort](../../experiments/littleproxy-multitarget/cohort.json) has SHA-256
`63717a612e79a8dc2ef91fc0b11abed978acab1a12eea463cc43903d957da2c4`.
