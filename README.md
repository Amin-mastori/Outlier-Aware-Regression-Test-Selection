# Outlier Aware Regression Test Selection

This project selects which Java regression tests to run when there is time for
only part of the suite. It uses historical test coverage, failure history, and
relevance to changed code to prioritize tests. It evaluates whether keeping
outliers eligible for selection helps find failures before a deadline.

The Python implementation compares DBSCAN, HDBSCAN, and OPTICS with selection
from the full test pool. The comparison also includes classical baselines and a
local Qwen scorer. [Experiment results](docs/results.md) ·
[Reproduction guide](docs/protocol/reproduction.md)

## What the experiments found

The latest live comparison used four previously unused Defects4J faults from
Apache Commons CLI and Commons CSV. Each had one verified failing test class.
Ten method variants ran under five time budgets on the same machine, for 200
trials and 1,057 test-class invocations.

| Method | 20% budget, decision included | 80% budget, decision included | 80% budget, test execution only |
| --- | ---: | ---: | ---: |
| Full pool, linear risk | 1 / 4 | 3 / 4 | 3 / 4 |
| DBSCAN, combined distance and linear risk | 1 / 4 | 2 / 4 | 2 / 4 |
| HDBSCAN, linear risk | 2 / 4 | 3 / 4 | 3 / 4 |
| OPTICS, linear risk | 1 / 4 | 1 / 4 | 1 / 4 |
| DBSCAN, coverage only and linear risk | 2 / 4 | 3 / 4 | 3 / 4 |
| Full pool, Qwen | 0 / 4 | 0 / 4 | 4 / 4 |
| HDBSCAN, Qwen | 0 / 4 | 0 / 4 | 4 / 4 |

Decision-inclusive results assume the historical features are ready. When the
deadline also covered feature extraction, **all 200 trials exceeded it and
recorded zero on-time detections**. On the earlier three-fault Commons CLI replay,
retaining DBSCAN outliers yielded **3 of 4** failing classes by the 30% deadline,
compared with **0 of 4** when outliers were excluded. The effect varied across
cohorts and budgets. [Live results](docs/protocol/end-to-end-regression-study.md) ·
[Outlier comparison](docs/protocol/dbscan-outlier-sensitivity.md)

## How selection works

1. Build one profile per Java test class from historical coverage and timing,
   earlier failures, and coverage of changed production files.
2. Measure test similarity using Jaccard distance for coverage and a distance
   over normalized numerical features. The combined view gives equal weight
   to the two distances in the live comparison.
3. Use the cluster medoids and the tests labeled as outliers as candidates.
   The full-pool control admits every candidate class.
4. Choose a subset that maximizes total priority within the sum of estimated
   test times. The linear and Qwen scorers receive the same three risk signals.
5. Evaluate the selected classes against the target's observed outcomes.
   A failure counts by a deadline when the class completes within that deadline.

An outlier is a test the clustering algorithm places outside its clusters.
A failing test is a class whose execution reports a failure. The project keeps
these two observations separate. [Selection code](src/outlier_aware_rts/selection) ·
[Live experiment plan](experiments/end-to-end-regression-study/plan.json)

## Reproduce the results

Use Python 3.12 and uv, the environment used by the repository's CI. Run the
commands from the repository root in Linux, WSL, or a GitHub Codespace. Choose a
fresh output directory for each replay.

```bash
uv sync --locked --all-groups

# Rebuild the earlier comparison tables and three plots.
uv run --no-sync python -m scripts.reproduce_results replay \
  --verify-published --output-directory results/runs/reference-replay

# Recompute the published summary of the 200 recorded live trials.
uv run --no-sync python -m scripts.run_end_to_end_regression_study replay \
  --verify-published --output-directory results/runs/live-replay

uv run --no-sync pytest
```

The replay commands read checked-in data. For fresh Java or model measurements,
follow the setup in the [reproduction guide](docs/protocol/reproduction.md) and
the [live capture instructions](docs/protocol/end-to-end-regression-study.md#reproduction).

## Where to look

| Path | Contents |
| --- | --- |
| [`docs/results.md`](docs/results.md) | Datasets, experimental stages, interpretations, and links to the evidence |
| [`docs/protocol/`](docs/protocol) | Experiment protocols, detailed results and setup instructions |
| [`experiments/`](experiments) | Registered plans, reference data and results, and reproducible plots |
| [`src/outlier_aware_rts/`](src/outlier_aware_rts) | Data, features, distance, clustering, test selection, and evaluation |
| [`scripts/`](scripts) | Data preparation, live capture, replay, and reporting commands |
| [`configs/`](configs) and [`data/`](data) | Experiment settings, data provenance, and input directory conventions |
| [`tests/`](tests) and [`.github/workflows/`](.github/workflows) | Tests, quality checks, and replay checks |
| [`results/`](results) | Local output directories for new experiment runs |

The tracked evidence contains compact observations and summaries. Larger
third-party archives and fresh experiment outputs are kept in the configured
working directories. [Data setup and provenance](data/README.md)

## License

The project's original implementation is available under the [MIT License](LICENSE).
Third-party datasets, benchmark code, and model weights follow their respective
terms. See [Data setup and provenance](data/README.md).
