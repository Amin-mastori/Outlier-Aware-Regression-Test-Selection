# LittleProxy Cluster Coverage Fill

## Objective

The [equal-budget comparison](littleproxy-budget-comparison.md) found that
the proposed nomination rule left budget unused after selecting its medoid
and outliers. This experiment evaluates a separate option that can use the
remaining budget on ordinary cluster members. The original selector and its
default behavior are kept for comparison.

## Selection policy

1. Select the medoids and outliers with the existing estimated-time budget.
2. Keep that selection and its order. Count its execution cost and historical
   line coverage against the same budget.
3. Among un-nominated members of the eligible clusters, choose the test with
   the highest number of newly covered historical lines per estimated second.
   Break ties by the number of new lines, then by test identifier.
4. Stop when no remaining member both fits and adds a new historical line.

The pilot starts with the existing neutral-risk diagnostic when every native
risk score is zero. Comparing with the same diagnostic isolates the effect of
the additional nomination rule. The coverage fill does not use target test
outcomes, increase the estimated cap, or replace primary picks.

## Reproduction

Use the same historical coverage, source-job manifest, and five budget ratios
as the previous comparison. Freeze the new selections before scoring them
with the archived target outcomes:

```bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-131004893/per-test-coverage/inputs"
run=results/runs/littleproxy-cluster-coverage-fill-v1
mkdir -p "$run"

uv run --no-sync python scripts/run_littleproxy_budget_comparison.py select \
  --coverage data/processed/rtptorrent/1.1/job-131004893/per-test-line-coverage-v1 \
  --manifest "$inputs/test-classes.csv" --provenance "$inputs/provenance.json" \
  --repository "$root/repositories/adamfisk-littleproxy.git" \
  --cluster-coverage-fill --output "$run/selections.json"

uv run --no-sync python scripts/run_littleproxy_budget_comparison.py evaluate \
  --selection "$run/selections.json" \
  --rtptorrent data/external/rtptorrent/1.1/rtp-torrent-v11.zip \
  --output "$run/comparison.json"
```

## Interpretation

This target has already been used to find the nomination problem, so the
repeat is a development-case diagnostic. Enforcing the estimated budget does
not resolve underestimation of target duration. The report therefore keeps
historical coverage, full-subset failure recall, and simulated detection at
the recorded-time cap separate.

## Results

The added option produced five more plans. All 195 previous selections and
their target evaluation rows reproduced exactly. The source inventory still
contained 38 tests, with 1,988 distinct historical covered lines. The
neutral-risk starting selection remained five tests covering 1,201 lines
at every budget. It missed the one failing target class.

| Budget | Filled tests | Historical lines | Estimated s | Recorded s, full list | Failure in list | Failure by cap |
| ---: | ---: | ---: | ---: | ---: | --- | --- |
| 10% | 14 | 1,472 (74.0%) | 14.22 | 14.82 | No | No |
| 20% | 18 | 1,528 (76.9%) | 27.10 | 98.62 | Yes | No |
| 30% | 18 | 1,587 (79.8%) | 43.39 | 115.78 | Yes | No |
| 50% | 21 | 1,627 (81.8%) | 74.42 | 137.70 | Yes | No |
| 80% | 22 | 1,635 (82.2%) | 104.61 | 167.97 | Yes | Yes |

At 30%, the added tests raised historical coverage by 386 lines and included
the failed class. The class still did not finish by the recorded-time cap.
At 80%, cluster fill and plain greedy additional coverage both covered 1,635
historical lines and detected the failure before the simulated stop.

| 80% budget comparison | Tests in full list | First recorded failure | Full recorded cost |
| --- | ---: | ---: | ---: |
| Cluster coverage fill | 22 | 94.913 s | 167.972 s |
| Greedy additional coverage | 20 | 91.558 s | 164.617 s |

The added option improved the nomination-only diagnostic on this development
case. Greedy reached the same failure 3.355 seconds sooner at the 80% cap.
Both full lists still exceeded that cap, and the original CI timing remains
unverified.

Frozen selection SHA-256: `a42d317c3a893b5997b3fd99323e3b1449a8ae8d777253305b13c65606ae83d8`.
