# LittleProxy Failure-Target Budget Comparison

## Objective

Repeat the [multi-target comparison](littleproxy-multitarget.md) on archived
LittleProxy revisions with recorded test failures. Identify the failed
classes completed before each deadline by the DBSCAN selector, cluster
coverage fill, and the same baselines.

## Source and target sampling

Use historical coverage, class durations, and failure history from source
revision `d3cc639fb946d0bed342599a968da51a64bb138d` (Travis job `78691894`,
build `78691893`). It is the nearest archived three-job revision before the
earliest qualifying target in the three-job portion of the archived master
history. The source job is the first job of that matrix.

Scan the first-parent history from immediately after the source through
archived master tip `70edbe1c502d79449fb5ceb9d00cca6a0759d56f`. Exclude the
previous development target `6d8cdcd7a32c9a7ed51c13140201fbe9018d9aa9`.
Require a three-job Travis matrix, matching original and trigger revisions,
and an RTPTorrent job-to-commit match. For each revision, choose the failing
job with the lowest numeric build ID, then job ID. Retain the matrix
position in the cohort record. Eligibility uses a job-level flag derived
from recorded class failure and error counts. Failed class identities and
recorded target durations enter the evaluation only after all plans are
frozen. A failure-enriched sample can measure detection on these targets.
It cannot estimate the prevalence of failures or detection performance on
unselected revisions.

The fixed historical source precedes all targets in Git ancestry. Original
CI completion order remains unverified. Target jobs may occupy different
matrix positions, so environment differences can contribute to differences
between targets. All methods for each target face the same recorded job.

## Budget and scoring

Use the single historical job costs and the original **absolute** caps of
15.2193, 30.4386, 45.6579, 76.0965, and 121.7544 seconds. The percentage
labels refer to the original 152.193-second reference. Target changes are
computed against the first parent. Every comparison uses the same
historical source roster and the same 30 random seeds at each cap.

Score the ordered subset with archived durations and stop when the next
test cannot finish within the remaining time. Record failures completed
before the deadline, failures included anywhere in the planned subset,
and observed failed classes absent from the source candidates. A run with
a missing target outcome before the stopping point has unknown prefix
recall. Keep those runs out of the known-prefix denominator. Report the
observed runtime of each failing class to distinguish an unavailable class
from an eligible class whose duration exceeds a budget.

## Reproduction

Use the [historical coverage procedure](littleproxy-historical-coverage.md)
with source job `78691894` and earliest target job `81303547` at
`94b308413ee66a9cb83b9e9f4a0e911985e89c7d`. The older source POM has no
explicit Surefire `argLine` and can use JaCoCo's default instrumentation
with the clean source checkout. Keep the same pinned Java and JaCoCo
settings.

Freeze all selections from the repository root before evaluating.

~~~bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-78691894/per-test-coverage/inputs"
archive=data/external/rtptorrent/1.1/rtp-torrent-v11.zip
snapshot=data/external/travistorrent/internet-archive-2017-02-08/travistorrent_8_2_2017.csv.gz
run=results/runs/littleproxy-failure-targets-v1

uv run --no-sync python -m scripts.run_littleproxy_failure_targets freeze \
  --repository "$root/repositories/adamfisk-littleproxy.git" \
  --coverage data/processed/rtptorrent/1.1/job-78691894/per-test-line-coverage-v1 \
  --manifest "$inputs/test-classes.csv" --provenance "$inputs/provenance.json" \
  --rtptorrent "$archive" --travistorrent "$snapshot" --output-directory "$run"

uv run --no-sync python -m scripts.run_littleproxy_failure_targets evaluate \
  --rtptorrent "$archive" --output-directory "$run"
~~~

The cohort records each selection's SHA-256. Evaluation checks every hash
and target identity before reading individual outcomes, then writes a
comparison file per target and a combined summary.

## Results

Four of 56 examined first-parent revisions qualified. The source replay
matched the archived verdicts for all 29 manifest classes and produced a
1,913-line coverage matrix. The selector used 28 historical classes after
excluding one with zero recorded duration. Those 28 costs total 99.611
seconds. The five caps continued to use the 152.193-second reference from
the previous stage. Each of the 800 frozen selections had a known
recorded-time execution prefix.

| Revision | Travis job / build | Matrix position (0-based) | Executed classes | Recorded failed class | Time (s) | In historical roster |
| --- | --- | ---: | ---: | --- | ---: | --- |
| `94b3084` | `81303547` / `81303545` | 1 | 29 | `EncryptedUDTChainedProxyTest` | 12.703 | Yes |
| `7374827` | `116517422` / `116517420` | 1 | 38 | `EndToEndStoppingTest` | 71.100 | Yes |
| `a6e6c34` | `123233391` / `123233388` | 2 | 38 | `UnencryptedUDTChainedProxyTest` | 74.505 | Yes |
| `34349a2` | `133623186` / `133623185` | 0 | 38 | `MitmWithEncryptedUDTChainedProxyTest` | 74.126 | No |

### Failed classes completed by the deadline

Each deterministic method ran once per target and cap. The table counts
completed failures across the four targets. A value of three means the
method found every failure present in the historical roster.

| Method | 10% (15.2193 s) | 20% (30.4386 s) | 30% (45.6579 s) | 50% (76.0965 s) | 80% (121.7544 s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| DBSCAN selector | 0 | 0 | 0 | 0 | 0 |
| DBSCAN with cluster coverage fill | 0 | 0 | 0 | 0 | 1 |
| DBSCAN neutral-risk diagnostic | 0 | 0 | 0 | 0 | 0 |
| Greedy additional coverage | 0 | 0 | 0 | 0 | 1 |
| Full-pool knapsack | 0 | 1 | 1 | 1 | 2 |
| Change-relevance ranking | 0 | 0 | 1 | 1 | 3 |
| Failure-history ranking | 0 | 0 | 1 | 1 | 2 |
| DBSCAN medoids only | 0 | 0 | 0 | 0 | 0 |
| Agglomerative medoids | 0 | 0 | 0 | 0 | 0 |
| HDBSCAN medoids and noise | 0 | 0 | 0 | 0 | 1 |

- `EncryptedUDTChainedProxyTest` first completed under a deterministic
  method at 20%, with full-pool knapsack. Change-relevance ranking and
  failure-history ranking first completed it at 30%.
- `EndToEndStoppingTest` completed at 80% under change-relevance
  ranking, failure-history ranking, full-pool knapsack, and HDBSCAN.
- `UnencryptedUDTChainedProxyTest` was in the cluster-fill selection
  at every cap. It completed at 80%, where cluster coverage fill, greedy
  additional coverage, and change-relevance ranking found it.
- `MitmWithEncryptedUDTChainedProxyTest` was outside the historical
  candidate roster, so none of the methods could schedule it.

The original DBSCAN selector completed no failures. Cluster coverage fill
completed one, matching greedy additional coverage. At 80%, change-relevance
ranking found all three rostered failures and gave the highest
deterministic recall on this cohort.

### Random baseline

Each cell gives the number of the 30 seeds that completed the failed class
within the budget for that target.

| Recorded failed class | 10% | 20% | 30% | 50% | 80% |
| --- | ---: | ---: | ---: | ---: | ---: |
| `EncryptedUDTChainedProxyTest` | 3/30 | 5/30 | 9/30 | 21/30 | 30/30 |
| `EndToEndStoppingTest` | 0/30 | 0/30 | 0/30 | 3/30 | 12/30 |
| `UnencryptedUDTChainedProxyTest` | 0/30 | 0/30 | 0/30 | 1/30 | 9/30 |
| `MitmWithEncryptedUDTChainedProxyTest` | 0/30 | 0/30 | 0/30 | 0/30 | 0/30 |

The two rostered failures whose individual runtimes exceeded 70 seconds
could fit at the 50% deadline in isolation. Some random orderings completed
them within that deadline. The deterministic orderings completed neither
by 50%, even when the class was in the selected subset.

### Frozen record

- [Frozen cohort](../../experiments/littleproxy-failure-targets/cohort.json) SHA-256 `f3288634ed02eb401edb31f007cdf333514cac70d7dcc53f8a301d3373e0591c`
- Coverage checksum-list SHA-256 `f63269b68b3772385f31686288789fd8b8d14b94fbc2a79056ce829656603c04`
