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

## Results

The profile contained five positive source durations for each of the 38
test classes, for 190 observations. The source job IDs were `131004893`,
`130056657`, `123234342`, `123233417` and `123233389`. For each cost policy,
the 200 selections used the same methods, budgets and random seeds. The
single-job results reproduced the prior cluster fill comparison exactly.

| Cost policy | Estimated suite s | Mean absolute error per class | Underestimates (of 38) | Full-list overruns (of 200) |
| --- | ---: | ---: | ---: | ---: |
| One source job | 152.193 | 2.251 s | 27 | 116 |
| Five-job median | 145.106 | 1.950 s | 16 | 108 |
| Five-job P90 | 164.653 | 2.356 s | 4 | 60 |

The overrun counts use the same mix of methods and budgets for each
estimator, including 150 random subsets. Median had the lowest mean
absolute error. P90 had fewer underestimates and full-list overruns.

| Cost policy | Estimated time for failing class | Cluster fill failure by the 80% cap | Greedy failure by the 80% cap |
| --- | ---: | ---: | ---: |
| One source job | 3.101 s | 94.913 s | 91.558 s |
| Five-job median | 3.508 s | 119.810 s | 117.485 s |
| Five-job P90 | 3.820 s | 115.779 s | 112.424 s |

`UnencryptedUDTChainedProxyTest` actually took `73.211` seconds in the
recorded target. The successful cases in the stop simulation remained the
same for all three profiles: cluster fill, plain greedy, and 9 of 30 random
runs at the 80% cap (`121.7544` seconds). None finished the failed class
within the 10%, 20%, 30%, or 50% caps. The multi-job estimates changed the
cost errors and scheduling order without improving detection in this
development case.

### Frozen inputs

| Artifact | SHA-256 |
| --- | --- |
| Duration profile | `81b9ec5ff39d2beadca34155b71df10513b77218a0b6682bbe38f46177ade733` |
| One source job selections | `a42d317c3a893b5997b3fd99323e3b1449a8ae8d777253305b13c65606ae83d8` |
| Five-job median selections | `ec764dcd3939c89041093be5ecc69c733de71280f1b072fb775397ac38f32860` |
| Five-job P90 selections | `e162f09719275f0a6dfc4aae79628bbb940adda29c78bcc01598ef3093024c7e` |
