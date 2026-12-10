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
