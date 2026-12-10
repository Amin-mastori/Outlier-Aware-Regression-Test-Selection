# LittleProxy Change-Relevance Comparison on Additional Failure Targets

## Objective

Compare the [DBSCAN change-relevance selector](littleproxy-dbscan-relevance.md)
with standalone change-relevance ranking on LittleProxy revisions outside
the earlier evaluation. Compare completed failed classes, their elapsed
completion times, and the estimated-budget selections.

## Historical source and target window

Use source revision `a506adac83bf84fafe1d23ed38717f0d5d7f9424`, represented
by Travis job `13866780` and build `13866779`. It is the most recent matched
single-job revision preceding all six additional failure targets and has
no recorded failures. Reconstruct the historical test coverage at this
revision. Test costs and failure history use its archived job.

Apply the [previous target eligibility rules](littleproxy-failure-targets.md)
to single-job builds on the archived master first-parent chain. Limit the
window to revisions strictly after the new source and strictly before
`d3cc639fb946d0bed342599a968da51a64bb138d`, the source of the previous
failure cohort. The pinned window keeps all earlier evaluated revisions
out of the new cohort. Select all qualifying revisions. Within each
revision use the lowest numeric build ID, then job ID, among the
matched failure-bearing runs. Eligibility again uses only the job-level
failure flag. The selected revisions and the source are distinct.

The cohort conditions on observed failures. First-parent ancestry
establishes revision ordering. The original CI completion order remains
unverified.

## Budget and scoring

Use the original absolute deadlines of 15.2193, 30.4386, 45.6579, 76.0965,
and 121.7544 seconds. The 152.193-second reference keeps these caps stable
across the two cohorts even though they use different historical source
jobs. Within each target, both rankings use the same test inventory, raw
change-impact scores, cost estimates, and recorded durations. Only the
priority given to DBSCAN medoids and outliers at tied relevance differs.

Score each frozen order against the archived durations. Compare the sets
of failed classes completed before each deadline. Record elapsed
completion times and cases selected with estimated costs that finish
after the cap.

## Reproduction

Use the [historical coverage procedure](littleproxy-historical-coverage.md)
for source job `13866780` and earliest target job `14862139` at
`6abc5c6112f1a807c4b099a9016dffbb100a3172`. In the detached source
checkout, remove the exact Surefire `argLine` for the legacy PGINSTRUMENT
agent. The replay runner verifies this sole POM change and JaCoCo supplies
its own Maven instrumentation arguments. Keep the existing pinned
Maven image, Java compatibility flags, and JaCoCo version.

Freeze the new cohort from the repository root before reading class outcomes.

~~~bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-13866780/per-test-coverage/inputs"
archive=data/external/rtptorrent/1.1/rtp-torrent-v11.zip
snapshot=data/external/travistorrent/internet-archive-2017-02-08/travistorrent_8_2_2017.csv.gz
run=results/runs/littleproxy-relevance-new-failure-targets-v1

uv run --no-sync python -m scripts.run_littleproxy_failure_targets freeze \
  --matrix-size 1 --before-revision d3cc639fb946d0bed342599a968da51a64bb138d \
  --dbscan-change-relevance \
  --repository "$root/repositories/adamfisk-littleproxy.git" \
  --coverage data/processed/rtptorrent/1.1/job-13866780/per-test-line-coverage-v1 \
  --manifest "$inputs/test-classes.csv" --provenance "$inputs/provenance.json" \
  --rtptorrent "$archive" --travistorrent "$snapshot" --output-directory "$run"

uv run --no-sync python -m scripts.run_littleproxy_failure_targets evaluate \
  --rtptorrent "$archive" --output-directory "$run"
~~~

The cohort index records the search window, matrix size, and each
selection's SHA-256. Evaluation validates the frozen index and plans before
opening target outcomes.
