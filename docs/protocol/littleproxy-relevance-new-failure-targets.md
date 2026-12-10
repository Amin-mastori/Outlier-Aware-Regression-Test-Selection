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

## Results

Six of 97 first-parent revisions qualified. The historical replay retained
15 of the 17 source manifest classes after `IdleTest` and
`EndToEndStoppingTest` produced verdicts that differed from the
archive in both the first replay and a serial retry. The matrix has 1,627
historical line columns. The retained suite cost is 293.354 seconds.
The deadline labels below refer to the unchanged 152.193-second reference.

Seven failed class observations were recorded across the six targets.
All seven were in the historical roster. Each of the 30 paired
comparisons had a known execution prefix for both methods.

### Failure detection and recorded overruns

The detection columns count completed failed classes across the six
targets at each deadline. An overrun means the recorded durations of the
full selected list exceed the deadline in the absence of the simulated
stop. Each selected list satisfied its estimated-time budget.

| Deadline | Standalone ranking detections | DBSCAN tie-break detections | Standalone full-list overruns | DBSCAN tie-break full-list overruns |
| --- | ---: | ---: | ---: | ---: |
| 10% (15.2193 s) | 0 | 0 | 0 / 6 | 0 / 6 |
| 20% (30.4386 s) | 0 | 0 | 6 / 6 | 3 / 6 |
| 30% (45.6579 s) | 1 | 1 | 5 / 6 | 0 / 6 |
| 50% (76.0965 s) | 1 | 1 | 5 / 6 | 5 / 6 |
| 80% (121.7544 s) | 1 | 1 | 5 / 6 | 5 / 6 |

| Revision | Travis job / build | Recorded failed classes | First failed completion by either method |
| --- | --- | --- | --- |
| `6abc5c6` | `14862139` / `14862138` | `EncryptedUDTChainedProxyTest` (33.290 s) | None completed |
| `b5796db` | `15729368` / `15729367` | `EncryptedUDTChainedProxyTest` (32.139 s) | 30% (32.139 s) |
| `e88cc97` | `15729978` / `15729977` | `ClientAuthenticationNotRequiredTCPChainedProxyTest` (89.227 s), `EncryptedUDTChainedProxyTest` (31.176 s) | None completed |
| `ee42c49` | `15732105` / `15732104` | `EncryptedUDTChainedProxyTest` (31.625 s) | None completed |
| `739bc04` | `15732158` / `15732157` | `EncryptedUDTChainedProxyTest` (32.131 s) | None completed |
| `1808a41` | `15732178` / `15732177` | `EncryptedUDTChainedProxyTest` (30.697 s) | None completed |

The two methods completed the same failed classes in all 30 comparisons.
Both completed `EncryptedUDTChainedProxyTest` on
`b5796db` in 32.139 seconds at the 30%, 50%, and 80% deadlines.
These are three observations of the same target-class pair. The other
six recorded failure observations never completed by any tested deadline.

The DBSCAN tie-break changed test membership in 20 settings and the
ordered selection in 25. Full-list overruns fell from 21 to 13 across the
30 paired settings. At 30%, both methods detected the same failure and
overruns fell from five to zero. At 80% on `e88cc97`, the
standalone ranking included
`ClientAuthenticationNotRequiredTCPChainedProxyTest` in its
estimated subset. The class did not complete before the recorded
deadline. The combined ranking did not select that class at this cap.

The result repeats the equality of completed failure sets on a new
cohort and shows a difference in recorded full-list overruns. Six
observations involved the same test class, and the targets came from a
single historical window with archived failures. The result is a
paired description of that cohort.

### Frozen record

- [Frozen cohort](../../experiments/littleproxy-relevance-new-failure-targets/cohort.json) SHA-256 `c3730183cedbf1ee9143a98de2826ecf4afb1ae34e574161963f86f317a221e0`
- Coverage checksum-list SHA-256 `d6818aa61c2e7c955ae213f1012a177239ebe78c14f98ad792468aa3c4d0e394`
