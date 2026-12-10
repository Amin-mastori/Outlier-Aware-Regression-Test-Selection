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

From the repository root, freeze all selections before evaluating:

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
