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
