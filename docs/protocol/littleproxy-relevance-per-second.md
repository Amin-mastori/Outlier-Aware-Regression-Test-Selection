# LittleProxy Change Relevance per P90 Second

## Objective

Test whether prioritizing change relevance per estimated second completes
more failed classes within a deadline than the current change-relevance
rankings. Reuse the [P90 failure cohort](littleproxy-failure-p90.md).

## Ranking and fixed inputs

For each historical test, divide its raw change-impact score by its positive
P90 duration in seconds. Rank by descending quotient. Break equal scores
by test identifier in the standalone method. In the DBSCAN variant, medoids
and noise points precede ordinary members at equal scores, and the test
identifier breaks the remaining ties. The greedy budget packer tries
affordable tests in this order.

Reuse the six target jobs, the 15 source candidates, the same recorded
outcomes, and the P90 profile already frozen for each target. Keep the
15.2193, 30.4386, 45.6579, 76.0965, and 121.7544 second deadlines. The
change-impact features and clustering stay fixed. Preserve the existing
selectors, baselines, and random seeds in the run output. A target with
all-zero change scores has equal per-second scores, so the existing
tie-breaking determines its order.

## Scoring and interpretation

Compare the failed-class identities completed under the recorded time
limit for each target, deadline, and tie-breaking rule. Keep the estimated
subset, completed prefix, and recorded full-list budget overrun distinct.
The targets are the six known failure-bearing archival revisions from the
previous experiment. This is a fixed-cohort comparison.

## Reproduction

Run the [P90 duration reassessment](littleproxy-failure-p90.md) through
evaluation, then freeze and score the per-second variants.

~~~bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-13866780/per-test-coverage/inputs"
archive=data/external/rtptorrent/1.1/rtp-torrent-v11.zip
reference=results/runs/littleproxy-failure-p90-v1
run=results/runs/littleproxy-relevance-per-second-v1

uv run --no-sync python -m scripts.run_littleproxy_relevance_per_second freeze \
  --reference-directory "$reference" --output-directory "$run" \
  --repository "$root/repositories/adamfisk-littleproxy.git" \
  --coverage data/processed/rtptorrent/1.1/job-13866780/per-test-line-coverage-v1 \
  --manifest "$inputs/test-classes.csv"

uv run --no-sync python -m scripts.run_littleproxy_relevance_per_second evaluate \
  --reference-directory "$reference" --output-directory "$run" --rtptorrent "$archive"
~~~

The freeze step retains the original P90 profile hashes and verifies the
reference selections. Evaluation checks the reference outcome rows and
writes one pair for each target, deadline, and tie-breaking rule.
