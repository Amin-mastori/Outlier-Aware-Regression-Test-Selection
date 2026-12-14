# LittleProxy Failure History When Change Relevance Is Zero

## Objective

Test whether historical class failures can guide test ordering when none
of the candidates cover changed production files. The preceding
[relevance-per-second experiment](littleproxy-relevance-per-second.md)
found an all-zero change-impact score on five of the six targets.

## Ranking rule and historical data

Keep ordinary change relevance for a target with any positive change-impact
score. When all scores are zero, rank by the historical failure rate
of each candidate. The rate is the number of eligible source jobs in
which the class failed or errored divided by the number in which it was
observed. Each archived class execution counts once per job.

Use only the class and job pairs in the frozen P90 duration profiles.
The same five historical jobs provide the timing and failure history.
Check the archive hash and historical pairs against the profiles before
using an outcome. Exclude target jobs, builds, and revisions. The
historical revisions are verified Git ancestors. Original CI completion
order remains unverified.

Preserve each reference ranking's tie-breaking rule. The standalone
ranking breaks ties by test identifier. The DBSCAN ranking gives medoids
and noise points priority at equal scores, then uses the identifier.
Use the same greedy budget packer.

## Fixed inputs and scoring

Use the same six archived targets, the same 15 candidates, the same
historical coverage, and the same P90 estimates. Keep the 15.2193,
30.4386, 45.6579, 76.0965, and 121.7544 second deadlines. The reference
selections and outcome rows must reproduce exactly. Compare the identities
of failed classes completed before each deadline and the recorded
overruns for the full selected lists.

The fallback was designed after observing the same cohort in earlier
experiments. The comparison measures effects on that known cohort.

## Reproduction

Run the [relevance-per-second comparison](littleproxy-relevance-per-second.md)
through evaluation. Then freeze the additional rankings and score the
same recorded outcomes.

~~~bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-13866780/per-test-coverage/inputs"
archive=data/external/rtptorrent/1.1/rtp-torrent-v11.zip
reference=results/runs/littleproxy-relevance-per-second-v1
run=results/runs/littleproxy-history-fallback-v1

uv run --no-sync python -m scripts.run_littleproxy_history_fallback freeze \
  --reference-directory "$reference" --output-directory "$run" \
  --coverage data/processed/rtptorrent/1.1/job-13866780/per-test-line-coverage-v1 \
  --manifest "$inputs/test-classes.csv" --rtptorrent "$archive"

uv run --no-sync python -m scripts.run_littleproxy_history_fallback evaluate \
  --reference-directory "$reference" --output-directory "$run" --rtptorrent "$archive"
~~~

The freeze step writes the historical execution and failure counts and
each selection's hash. Evaluation validates the frozen plans before
scoring and writes the paired outcomes.

## Results

All 1,290 reference selections and outcome rows were reproduced exactly.
The experiment added 60 selections across the six targets and five
deadlines. All paired recorded-time prefixes were known.

| Ranking | 10% | 20% | 30% | 50% | 80% | Full-list overruns |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Standalone change relevance | 0 | 0 | 1 | 1 | 1 | 6 / 30 |
| Standalone with historical failure fallback | 0 | 0 | 1 | 1 | 1 | 7 / 30 |
| DBSCAN change relevance | 0 | 0 | 1 | 1 | 1 | 5 / 30 |
| DBSCAN with historical failure fallback | 0 | 0 | 1 | 1 | 1 | 8 / 30 |

Both rankings with the historical fallback completed the same one of the
seven failed class observations as their references. They completed
`EncryptedUDTChainedProxyTest` on `b5796db` in 32.139 seconds
at the 30%, 50%, and 80% deadlines. That target had positive change
relevance, so it kept its previous ranking.

Across targets with zero change scores, the fallback changed the
selected order in 45 comparisons and changed test membership in 20.
Ten of the 15 candidates shared the same historical failure rate of
one in five. All ten failures came from historical job `13760502`.
Thus, the failure rate left the ten candidates tied, and the original
tie-breaking rules determined their relative ranks.

### Why the missed failures stayed out

In the five zero-change targets, the failing encrypted UDT class
had an estimated cost of 38.771 seconds. At the 121.7544-second
deadline, neither fallback had that much budget left when the class
came up. The authentication failure on `e88cc97` was selected
by both fallbacks at that deadline. Its own recorded runtime was
89.227 seconds against a P90 estimate of 30.124 seconds. The table
shows its scheduled completion if the selected order kept running.

| History fallback | Encrypted UDT rank | Budget left at that rank | Scheduled authentication completion |
| --- | ---: | ---: | ---: |
| Standalone with historical failure fallback | 4 | 28.9814 s | 147.919 s |
| DBSCAN with historical failure fallback | 5 | 12.2674 s | 165.322 s |

Full-list overruns use the recorded duration of every selected class.
Adding the fallback increased these overruns from six to seven for
standalone ranking and from five to eight for DBSCAN ranking. The
detection comparison concerns these six previously evaluated targets
and a historical failure signal concentrated in one archived job.

The [frozen cohort](../../experiments/littleproxy-history-fallback/cohort.json) has SHA-256 `1c1601880c2143e3addeafa346b0af856db1c3e32c676bbdb85998bcf605a297`.
