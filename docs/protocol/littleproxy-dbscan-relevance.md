# LittleProxy DBSCAN and Change-Relevance Ranking

## Objective

Test whether adding change-relevance ranking to the DBSCAN selector
increases the number of failed classes completed before a deadline on
the [same four failure targets](littleproxy-failure-targets.md). Retain
the native selector, cluster coverage fill, and the standalone
change-relevance ranking in the comparison.

## Ranking rule

Use only pre-target features from the failure-target experiment.
The change-impact score is the fraction of historical lines in
changed production files that the test covered. Rank all historical
candidates by decreasing change impact. At equal scores, DBSCAN medoids
and noise points precede ordinary cluster members. Order remaining ties
by test identifier. This is the same change-impact signal and packing
rule as the standalone ranking. The only change in ranking priority is
the DBSCAN tie-break.

Take each affordable test in order and skip tests whose estimated duration
does not fit the remaining time. Keep that order for the recorded-time
simulation. Ordinary members remain eligible, including when all change
scores are zero. No target verdict or duration enters the ranking.

## Comparisons

Use the historical source job `78691894`, the same 28 candidates and
single-job cost estimates, and the same absolute deadlines of 15.2193,
30.4386, 45.6579, 76.0965, and 121.7544 seconds. Require the previous four
target identities and identical existing selections, methods, and random
seeds before evaluating. This adds one deterministic selection per
target and cap.

Report completed failures by deadline, the identity of each detected
class, and how the combined ranking compares with both DBSCAN versions
and the standalone change-relevance ranking. The four targets were
selected for recorded failures and were examined in the prior experiment.
This follow-up measures behavior on that known cohort.

## Reproduction

Use the same archive, repository, manifest, and historical coverage paths
from the [failure-target experiment](littleproxy-failure-targets.md).
Set `run` to `results/runs/littleproxy-dbscan-relevance-v1`. Add
`--dbscan-change-relevance` to the `freeze` command and run the same
`evaluate` command against the new output directory.

The new cohort file records the opt-in rule and the SHA-256 of each
selection. Archive-based evaluation verifies those hashes before
reading individual target results.

## Results

The four target jobs, historical roster, durations, deadlines, clustering,
and 800 existing selection orders matched the previous experiment. The
evaluation reproduced the 800 existing outcome rows and scored the 20 new
selections. All 820 recorded-time execution prefixes were evaluable.

### Failed classes completed by the deadline

| Method | 10% (15.2193 s) | 20% (30.4386 s) | 30% (45.6579 s) | 50% (76.0965 s) | 80% (121.7544 s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| DBSCAN selector | 0 | 0 | 0 | 0 | 0 |
| DBSCAN with cluster coverage fill | 0 | 0 | 0 | 0 | 1 |
| DBSCAN with change-relevance ranking | 0 | 0 | 1 | 1 | 3 |
| Standalone change-relevance ranking | 0 | 0 | 1 | 1 | 3 |

At the 80% deadline, the combined ranking completed three of the four
recorded failures, including all three present in the historical roster.
Native DBSCAN completed zero and cluster coverage fill completed one.
The combined and standalone rankings completed identical failed classes
in all 20 matched target and budget settings.

| Target revision | Failed class | First deadline met by the combined ranking | Combined completion | Standalone completion at the same cap |
| --- | --- | ---: | ---: | ---: |
| `94b3084` | `EncryptedUDTChainedProxyTest` | 30% | 35.038 s | 35.038 s |
| `7374827` | `EndToEndStoppingTest` | 80% | 116.311 s | 110.597 s |
| `a6e6c34` | `UnencryptedUDTChainedProxyTest` | 80% | 98.937 s | 98.937 s |
| `34349a2` | `MitmWithEncryptedUDTChainedProxyTest` | Unavailable in the source roster | — | — |

Completion time is elapsed time from the start of the selected order,
including preceding tests. At 80%, the combined ranking completed
`UnencryptedUDTChainedProxyTest` in 98.937 s, compared with
116.659 s for cluster coverage fill. Compared with standalone ranking,
the DBSCAN tie-break delayed `EndToEndStoppingTest` by 5.714 s
at that cap and left the other two successful completion times unchanged.

The tie-break changed the ordered subset in 14 of 20 settings and selected
membership in six. Both rankings' full planned lists exceeded the
recorded deadline in 18 settings. The added change-impact ranking improved
detection over the two earlier DBSCAN variants in this cohort. The
DBSCAN tie-break yielded no additional detection over standalone ranking.
All four revisions were previously selected for recorded failures, and
original CI completion order remains unverified.

The [frozen cohort](../../experiments/littleproxy-dbscan-relevance/cohort.json) has SHA-256 `309c9103d7ce4d92e3728fc3e5c02ee76101fdd4cf825d1d9723ba9dc8566d83`.
