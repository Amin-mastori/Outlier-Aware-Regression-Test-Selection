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
