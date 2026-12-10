# LittleProxy Equal-Budget Comparison

## Scope

This controlled single-target reconstruction compares the implemented DBSCAN
selector and the classical baselines in the [research protocol](research_protocol.md).
The [historical coverage replay](littleproxy-historical-coverage.md) provides the
candidate inventory and per-test coverage. Source job `131004893` supplies one
recorded execution and the estimated cost per candidate. Target job `133623203`
supplies recorded verdicts and costs only during evaluation.

The source is an earlier Git revision. Completion before the original target
start remains unverified. These results concern one outcome-selected target job,
and failed test classes are a proxy rather than independently identified faults.

## Fixed settings

* Use the same historical coverage roster and positive source durations for all
  methods. Set budgets at 10%, 20%, 30%, 50%, and 80% of the total estimated time.
* Use the midpoint Jaccard weight `0.5`, DBSCAN `epsilon=0.2`, and `min_samples=3`.
  These are fixed pilot settings without tuning on the target.
* Use equal intrinsic risk weights and fit the 5th/95th-percentile normalizer
  on the source-derived features. Smooth failure rates with a `(1, 1)` prior
  and use a five-build recency half-life. The source-job cost estimate has one
  observation per candidate.
* Compute change relevance from historical line coverage on paths in the target
  first-parent diff. `pom.xml` has no corresponding covered Java lines in this
  pilot, so this signal is zero. Keep the candidate inventory independent of
  target results, including fully skipped outcomes.

## Methods

| Method | Selection rule |
| --- | --- |
| Proposed, native | DBSCAN medoids and noise with the implemented intrinsic-risk budget solver |
| Proposed, neutral fallback | Same nomination and solver, using equal positive scores only when every native score is zero |
| DBSCAN medoids only | Same DBSCAN partition, with noise excluded from the solver |
| Agglomerative medoids | Average linkage on the same distances, then one medoid per cluster |
| HDBSCAN | Precomputed distances with minimum cluster size and samples both set to three; use medoids and noise |
| Full-pool knapsack | Same risk solver over the full candidate inventory |
| Failure-history ranking | Source smoothed failure rate, with ties by test ID |
| Change-relevance ranking | Source coverage relevance to changed paths, with ties by test ID |
| Greedy additional coverage | Best newly covered historical lines per estimated second until no feasible gain remains |
| Random | Budgeted packing by permutation for 30 seeds starting at `20260827`; report the mean |

For the medoid and full-pool alternatives, use the same zero-score fallback as
the proposed diagnostic. Rankings and random packing skip tests that do not
fit in the remaining budget. The native method keeps its existing behavior,
including returning an empty subset when every score is zero.

## Reproduction

Run the two phases in order from the repository root. The `select` phase has
no argument for a target results archive. The `evaluate` phase reads the saved
selections, verifies the result-member hash, and records the selections' hash.

```bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-131004893/per-test-coverage/inputs"
run=results/runs/littleproxy-equal-budget-v1
mkdir -p "$run"

uv run --no-sync python scripts/run_littleproxy_budget_comparison.py select \
  --coverage data/processed/rtptorrent/1.1/job-131004893/per-test-line-coverage-v1 \
  --manifest "$inputs/test-classes.csv" --provenance "$inputs/provenance.json" \
  --repository "$root/repositories/adamfisk-littleproxy.git" \
  --output "$run/selections.json"

uv run --no-sync python scripts/run_littleproxy_budget_comparison.py evaluate \
  --selection "$run/selections.json" \
  --rtptorrent data/external/rtptorrent/1.1/rtp-torrent-v11.zip \
  --output "$run/comparison.json"
```

## Interpretation

Report selected counts, estimated costs, failed-class recall, historical line
coverage and recorded target costs. Recall uses all executed failing target
classes as its denominator and records any failures outside the candidate pool.
Actual recorded costs may exceed the common estimated cap. When a selected
class has no executed outcome, the recorded cost and the budget overrun are
unknown for that run. Means for recorded costs use only complete runs and the
report includes their count. Historical coverage measures lines in the source
matrix. Ordering-dependent metrics are outside this subset comparison because
the exact selector does not establish an execution order.
