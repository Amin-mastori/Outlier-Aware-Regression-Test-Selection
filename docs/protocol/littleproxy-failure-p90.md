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

## Results

The P90 profile used one archived job from each of five first-parent
revisions. Thirteen classes had five positive observations.
`NetworkUtilsTest` and `ProxyUtilsTest` each had one,
so their estimates equalled the original source costs. Seven of the
15 costs changed. The estimated suite cost rose from 293.354 to
341.116 seconds.

| Historical job | Build | Revision |
| --- | --- | --- |
| `13866780` | `13866779` | `a506ada` |
| `13760851` | `13760850` | `120f31a` |
| `13760502` | `13760501` | `73653ee` |
| `13683018` | `13683017` | `cf514db` |
| `13221140` | `13221139` | `b036fd0` |

### Why six failures were missed

At the largest cap (121.7544 s), all seven recorded failed classes were
in the source roster and each individual recorded runtime fit the cap.
The single-job trace accounts for the six missed observations.

- In `6abc5c6`, `e88cc97`, `ee42c49`, `739bc04`, `1808a41`, both rankings passed over
  `EncryptedUDTChainedProxyTest` because affordable tests earlier
  in the order had used too much estimated budget. The remaining
  budgets were 16.5774 s for standalone ranking and 28.2404 s for the
  DBSCAN ranking, versus a 33.503 s estimate for that class.
- In `e88cc97`, the standalone ranking selected
  `ClientAuthenticationNotRequiredTCPChainedProxyTest`.
  Its recorded runtime was 89.227 s against an estimate of 30.124 s.
  Including preceding tests, its recorded completion would have been at
  224.546 s. The DBSCAN ranking had 28.2404 s left when it reached the
  class, so it passed over it.

### P90 at the same deadlines

Each detection column counts completed failed classes across the six
targets at one cap. Full-list overruns use recorded durations of the
entire selected list across the 30 target and budget settings.

| Cost estimate | Method | 10% | 20% | 30% | 50% | 80% | Full-list overruns |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single historical job | Standalone change relevance | 0 | 0 | 1 | 1 | 1 | 21 / 30 |
| Single historical job | DBSCAN change-relevance ranking | 0 | 0 | 1 | 1 | 1 | 13 / 30 |
| Historical P90 | Standalone change relevance | 0 | 0 | 1 | 1 | 1 | 6 / 30 |
| Historical P90 | DBSCAN change-relevance ranking | 0 | 0 | 1 | 1 | 1 | 5 / 30 |

P90 preserved the identity of every detected failure across all 60
matched method, target, and deadline comparisons. Both rankings still
completed only `EncryptedUDTChainedProxyTest` on `b5796db`,
in 32.139 s at the 30%, 50%, and 80% caps.

At 80%, the five omitted encrypted UDT failures had a higher estimate of
38.771 s, with 6.3484 s remaining in the standalone ranking and 10.4434 s
in the DBSCAN ranking. In `e88cc97`, the authentication test's
P90 estimate stayed at 30.124 s. Standalone ranking passed over it and the
DBSCAN ranking selected it. Its recorded scheduled completion would
have been at 165.323 s, after the deadline.

The mean absolute class-duration error across the six targets went from
4.037 s to 2.722 s. Full-list overruns dropped from 21 to six for
standalone ranking and from 13 to five for the DBSCAN ranking. These
scheduling improvements apply to the observed cohort. Detection still
depends on priority and on large test-specific timing deviations.

The [frozen P90 cohort](../../experiments/littleproxy-failure-p90/cohort.json) has SHA-256 `230eba93c660978c225542aeab204340f304ce5236a5934cd45e24b3d2f7b29c`.
