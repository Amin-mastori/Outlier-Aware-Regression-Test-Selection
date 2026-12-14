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
