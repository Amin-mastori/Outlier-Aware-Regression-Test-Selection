# LittleProxy P90 Duration Reassessment and Failure Diagnosis

## Objective

Explain the failures missed in the
[six-target ranking comparison](littleproxy-relevance-new-failure-targets.md) and repeat both change-relevance
rankings using a historical 90th-percentile runtime estimate.

## Fixed inputs

Use the same six frozen target jobs, historical coverage, 15 test classes,
ranking rules, and random seeds. Keep the 15.2193, 30.4386, 45.6579, 76.0965,
and 121.7544 second deadlines defined by the previous 152.193-second reference.
The estimated cost of the new suite does not redefine the absolute caps.

## Historical duration estimate

Start with the same source job `13866780` and take the four nearest earlier
compatible first-parent revisions. Skip revisions with no matching archived
single-job build. Verify the Travis matrix position and RTPTorrent
job-to-revision association. The same observations are used for each target,
and all selected source revisions precede every target in Git ancestry.
Use only positive durations of executed classes and discard duplicate
job/class rows. Compute the nearest-rank 90th percentile for each class.
With at most five observations this is the largest observed duration.
Original CI completion order remains unverified.

## Failure diagnosis

For each policy, target, method, and deadline, reconstruct the full
priority order and verify that packing it reproduces the frozen selection.
For an omitted failure, record its estimated cost and the budget remaining
after affordable higher-ranked tests. For a selected failure, sum recorded
durations through its position and check whether it completed by the
deadline. Preserve unknown prefixes when an outcome is unavailable.

## Reproduction

Run the
[previous failure-target comparison](littleproxy-relevance-new-failure-targets.md) first to obtain the verified
single-job plans. From the repository root, reuse the same coverage and
manifest.

~~~bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-13866780/per-test-coverage/inputs"
archive=data/external/rtptorrent/1.1/rtp-torrent-v11.zip
snapshot=data/external/travistorrent/internet-archive-2017-02-08/travistorrent_8_2_2017.csv.gz
reference=results/runs/littleproxy-relevance-new-failure-targets-v1
run=results/runs/littleproxy-failure-p90-v1
coverage=data/processed/rtptorrent/1.1/job-13866780/per-test-line-coverage-v1

uv run --no-sync python -m scripts.run_littleproxy_failure_p90 freeze \
  --reference-directory "$reference" --output-directory "$run" \
  --coverage "$coverage" --manifest "$inputs/test-classes.csv" \
  --rtptorrent "$archive" --travistorrent "$snapshot" \
  --repository "$root/repositories/adamfisk-littleproxy.git"

uv run --no-sync python -m scripts.run_littleproxy_failure_p90 evaluate \
  --reference-directory "$reference" --output-directory "$run" \
  --coverage "$coverage" --manifest "$inputs/test-classes.csv" --rtptorrent "$archive"
~~~

The freeze step writes selection hashes and source history identities. The
evaluation produces the paired failure traces and the comparable recorded
outcomes. The traces explain misses under the frozen order and observed
durations.
