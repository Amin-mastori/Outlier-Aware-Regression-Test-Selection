# LittleProxy retrospective coverage run

Use the checksummed line-coverage artifact for LittleProxy job `133623203` to
exercise Jaccard distance, DBSCAN, automatic nomination of medoids and
outliers, and budgeted selection on the same input. Run this from the repository
root in the project environment:

```bash
uv run --no-sync python scripts/run_retrospective_coverage_demo.py \
  data/processed/rtptorrent/1.1/job-133623203/per-test-line-coverage-v1 \
  --epsilon 0.2 --min-samples 2 --budget-tests 5
```

The settings are illustrative. Each test has a cost of one budget unit
and an equal priority. The reported coverage is the union of artifact lines
covered by the selected tests. The artifact was produced by replaying the target
and its row eligibility uses agreement with its recorded outcomes. Keep this
output separate from evaluation of selection before a target build starts.

For a prospective-input run, source the candidate inventory and coverage
before the target, join execution records to verified CI build start and
finish times, and then use `summarize_pre_target_history`. Missing completion
times remain unknown. Build or job IDs, Git commit times, and durations whose
wall-clock semantics have not been verified are insufficient evidence of
completion. A candidate with no positive historical duration has no estimate;
define an explicit cost policy before evaluating it. Target outcomes are
reserved for evaluation after selection.
