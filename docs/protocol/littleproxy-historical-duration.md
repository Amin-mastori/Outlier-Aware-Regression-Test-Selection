# LittleProxy Historical Duration Estimates

## Objective

The [cluster coverage fill experiment](littleproxy-cluster-coverage-fill.md)
showed that estimated time could remain well below the time recorded for the
target. This development case compares the original one-job costs with a
five-job median and a conservative nearest-rank 90th percentile. The test
inventory, coverage, risk inputs, clustering and budget caps are held fixed.

## Source window

Use the archived job from the historical coverage source and the four
immediately preceding revisions on the target's first-parent chain. Each
revision contributes one Travis job at the same ordinal position and with the
same matrix size as the source job. If a revision has several matching builds,
choose the smallest numeric build ID. The job must be present in both datasets
and its Travis original revision and trigger revision must agree. Discard zero
durations, fully skipped observations, and ambiguous duplicate job/class rows.
Require the source job's costs to reproduce the original plan exactly.

Matrix position is an alignment rule, not evidence that the underlying CI
environments were identical. Git ancestry does not verify when the original
CI builds finished. This profile is a revision-ordered reconstruction and
excludes the held-out target job and build from estimation.

## Estimates and shared caps

For each retained test class, use the median or the nearest-rank P90 of its
available positive source durations. With five or fewer observations, P90 is
the largest observed duration. Every policy still uses the original
152.193-second reference suite and the same 10%, 20%, 30%, 50%, and 80% caps.
Recompute selections with the new costs and preserve both the full-subset
and recorded-time stop outcomes from the comparison protocol.

## Reproduction

Run the [cluster fill comparison](littleproxy-cluster-coverage-fill.md) first
and retain its frozen `selections.json`. Then run these commands from the
repository root:

```bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-131004893/per-test-coverage/inputs"
source=results/runs/littleproxy-cluster-coverage-fill-v1/selections.json
archive=data/external/rtptorrent/1.1/rtp-torrent-v11.zip
run=results/runs/littleproxy-duration-profile-v1
mkdir -p "$run"

uv run --no-sync python scripts/prepare_littleproxy_duration_profile.py \
  --reference-plan "$source" --rtptorrent "$archive" \
  --travistorrent data/external/travistorrent/internet-archive-2017-02-08/travistorrent_8_2_2017.csv.gz \
  --repository "$root/repositories/adamfisk-littleproxy.git" \
  --output "$run/profile.json"

for estimator in median p90; do
  uv run --no-sync python scripts/run_littleproxy_budget_comparison.py select \
    --coverage data/processed/rtptorrent/1.1/job-131004893/per-test-line-coverage-v1 \
    --manifest "$inputs/test-classes.csv" --provenance "$inputs/provenance.json" \
    --repository "$root/repositories/adamfisk-littleproxy.git" --cluster-coverage-fill \
    --duration-profile "$run/profile.json" --duration-estimator "$estimator" \
    --output "$run/$estimator-selections.json"
done

uv run --no-sync python scripts/run_littleproxy_budget_comparison.py evaluate \
  --selection "$source" --rtptorrent "$archive" --output "$run/single-comparison.json"
for estimator in median p90; do
  uv run --no-sync python scripts/run_littleproxy_budget_comparison.py evaluate \
    --selection "$run/$estimator-selections.json" --rtptorrent "$archive" \
    --output "$run/$estimator-comparison.json"
done
```

Compare class-level mean absolute error and the number of underestimates
using matched, executed target classes. For budgeted methods also report
full-subset overruns and which failures finish within each fixed cap.
This target has been used in prior development and does not provide an
independent evaluation of cost policies.
