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
matrix. The primary metrics describe subsets. A separate stop simulation uses
the order already frozen in the exact and heuristic method outputs.

## Pilot results

The source roster contained 38 candidates with an estimated suite duration of
`152.193` seconds. The target had 38 executed classes, two fully skipped
classes and one recorded failing class, `UnencryptedUDTChainedProxyTest`. That
class was in the common source roster. All 195 selections met their estimated
caps. The frozen selection SHA-256 was
`3b329a757f8cd1e5423abfeba6587b6b6b789fea82c05127751618672078e8f1`.

### Failed-class recall by estimated-budget ratio

| Method | 10% | 20% | 30% | 50% | 80% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Proposed (native) | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| Proposed (neutral-risk diagnostic) | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| DBSCAN medoids only | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| Agglomerative medoids | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| HDBSCAN medoids and noise | 0.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Full-pool knapsack | 0.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Failure-history ranking | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| Change-relevance ranking | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| Greedy additional coverage | 0.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Random (mean of 30) | 13.3% | 26.7% | 23.3% | 50.0% | 76.7% |

### Illustration at the 30% budget

The common estimated limit was `45.6579` seconds. The historical line count
was `1,988`. The recorded duration is the sum for selected test classes in
the archived target, rather than a new run at a time limit.

| Method | Classes | Estimated s | Recorded s | Historical coverage |
| --- | ---: | ---: | ---: | ---: |
| Proposed (native) | 0 | 0.00 | 0.00 | 0.0% |
| Proposed (neutral-risk diagnostic) | 5 | 5.32 | 5.78 | 60.4% |
| DBSCAN medoids only | 1 | 2.72 | 3.13 | 58.4% |
| Agglomerative medoids | 5 | 5.32 | 5.78 | 60.4% |
| HDBSCAN medoids and noise | 19 | 43.91 | 115.14 | 72.6% |
| Full-pool knapsack | 26 | 45.34 | 117.07 | 76.7% |
| Failure-history ranking | 21 | 45.08 | 36.72 | 75.7% |
| Change-relevance ranking | 21 | 45.08 | 36.72 | 75.7% |
| Greedy additional coverage | 17 | 44.18 | 116.13 | 79.9% |
| Random (mean of 30) | 16.5 | 45.45 | 58.93 | 74.8% |

### Findings

- Native risk was zero for every candidate, so the existing cost tie-break
  returned the empty subset at every budget. The neutral-risk diagnostic
  selected the only DBSCAN medoid and four outliers at every budget. The
  failing class was a member of the cluster and was neither its medoid nor
  an outlier, so this diagnostic still missed it.
- Greedy additional coverage, full-pool knapsack, and HDBSCAN included the
  failing class at 20% and above, but each of those selections exceeded its
  budget when measured using recorded target durations. The failing class
  was estimated at `3.101` seconds from the source and took `73.211` seconds
  in the target.
- No full selected subset both found the failing class and fit its cap when
  measured using recorded target durations, including the 150 random subsets.
  These results identify two separate limits in this example: candidate
  nomination can miss an ordinary cluster member, and a single previous
  duration can badly underestimate target cost.

The results describe one outcome-selected target job and one failing class.
Original CI precedence remains unverified. This run does not establish a
general advantage for any method.

### Recorded-time stop simulation

Using each already frozen order, the simulation accumulated the archived
durations sequentially. A test contributed a verdict only if it finished by
the common cap. It stopped before crediting the first test that could not
finish within the remaining time. For exact subsets the frozen order is
lexicographic, so the diagnostic does not evaluate a learned priority. It does not
model setup time, parallelism, or a new test execution.

| Method | 10% | 20% | 30% | 50% | 80% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Greedy additional coverage | 0% | 0% | 0% | 0% | 100% |
| Random (30 runs) | 0% | 0% | 0% | 0% | 30% (9/30) |
| All other methods | 0% | 0% | 0% | 0% | 0% |

At 80%, the greedy ordering finished the failing class within `121.7544`
seconds even though the full selected subset would have overrun the cap.
This distinction is why full-subset recall and the stop simulation are
reported separately.
