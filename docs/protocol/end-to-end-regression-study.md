# End-to-End Regression Test Selection on Independent Defects4J Faults

This study runs the registered density-based, full-pool, and local Qwen policies on four
held-out Commons CLI and Commons CSV faults. The live comparison used one private
x86-64 Ubuntu Codespace with two visible CPUs and the pinned Java 11 environment.
It captured 200 selection and execution trials and made
1,057 selected test-class invocations.
[Registered experiment plan](../../experiments/end-to-end-regression-study/plan.json)

## Cases and feature preparation

| Case | Issue | Candidate classes | Historical profiles | Failing classes | Checkout and build (s) | Extraction (s) |
| --- | --- | --- | --- | --- | --- | --- |
| Cli-10 | CLI-156 | 22 | 22 | 1 | 27.523 | 31.512 |
| Cli-13 | CLI-61 | 45 | 44 | 1 | 31.860 | 75.086 |
| Csv-1 | CSV-75 | 5 | 5 | 1 | 30.258 | 11.110 |
| Csv-2 | CSV-96 | 9 | 8 | 1 | 23.365 | 16.533 |

Historical execution times and coverage come from each buggy revision's direct parent.
The CSV historical checkouts reuse the Defects4J-generated Maven Ant adapter when the
buggy and historical POMs are byte-identical. The historical Cli-13 build uses
Windows-1252 for its source encoding. The class roster is available before selection.
The verified buggy-suite failures are used to evaluate the frozen selections.

## Deadlines and measurement

Each deadline is the registered percentage of the target's estimated full-suite cost.
The full-pool and density-gated arms use the same test costs and knapsack solver.
DBSCAN, HDBSCAN, and OPTICS use the previous comparison settings. The two DBSCAN
distance ablations use coverage alone or metadata alone. The linear score and the pinned
Qwen model use the same three pre-target risk signals.

The trial order is fixed by the registered seed. Each selected class runs in a live JVM.
The capture executes the selected order to record its total cost and completion times.
A failing class counts toward a deadline only if it completes by that deadline.

| Timeline | Phases charged against the same deadline |
| --- | --- |
| Execution only | Live test execution |
| Prepared features | Feature loading, selection, and live test execution |
| From extraction | Historical feature extraction and all prepared-feature phases |
| From checkout | Checkout and build plus all extraction-to-execution phases |

The model phase includes local model startup and scoring. Historical preparation,
distance and scoring phases shared by several budgets are measured once per target and
charged to every arm that uses them. Wall time adds the measured serial phases. Peak
memory takes the largest sampled aggregate process-tree RSS across the charged phases.
RSS is sampled every 10 milliseconds and may include shared resident pages in multiple processes.

## Failing classes detected before each deadline

Each cell shows failing target-class instances detected out of the four verified instances.

### Execution-only deadlines

| Pool | Scorer | 10% | 20% | 30% | 50% | 80% |
| --- | --- | --- | --- | --- | --- | --- |
| Full pool | Linear risk | 0 / 4 | 1 / 4 | 2 / 4 | 3 / 4 | 3 / 4 |
| Full pool | Qwen | 0 / 4 | 0 / 4 | 2 / 4 | 2 / 4 | 4 / 4 |
| DBSCAN | Linear risk | 0 / 4 | 1 / 4 | 1 / 4 | 2 / 4 | 2 / 4 |
| DBSCAN | Qwen | 0 / 4 | 0 / 4 | 1 / 4 | 1 / 4 | 2 / 4 |
| HDBSCAN | Linear risk | 0 / 4 | 2 / 4 | 2 / 4 | 3 / 4 | 3 / 4 |
| HDBSCAN | Qwen | 0 / 4 | 0 / 4 | 2 / 4 | 3 / 4 | 4 / 4 |
| OPTICS | Linear risk | 0 / 4 | 1 / 4 | 1 / 4 | 1 / 4 | 1 / 4 |
| OPTICS | Qwen | 0 / 4 | 0 / 4 | 0 / 4 | 1 / 4 | 1 / 4 |
| DBSCAN, coverage only | Linear risk | 0 / 4 | 2 / 4 | 2 / 4 | 3 / 4 | 3 / 4 |
| DBSCAN, metadata only | Linear risk | 0 / 4 | 1 / 4 | 1 / 4 | 2 / 4 | 2 / 4 |

### Deadlines with prepared features and decision cost charged

| Pool | Scorer | 10% | 20% | 30% | 50% | 80% |
| --- | --- | --- | --- | --- | --- | --- |
| Full pool | Linear risk | 0 / 4 | 1 / 4 | 2 / 4 | 3 / 4 | 3 / 4 |
| Full pool | Qwen | 0 / 4 | 0 / 4 | 0 / 4 | 0 / 4 | 0 / 4 |
| DBSCAN | Linear risk | 0 / 4 | 1 / 4 | 1 / 4 | 2 / 4 | 2 / 4 |
| DBSCAN | Qwen | 0 / 4 | 0 / 4 | 0 / 4 | 0 / 4 | 0 / 4 |
| HDBSCAN | Linear risk | 0 / 4 | 2 / 4 | 2 / 4 | 3 / 4 | 3 / 4 |
| HDBSCAN | Qwen | 0 / 4 | 0 / 4 | 0 / 4 | 0 / 4 | 0 / 4 |
| OPTICS | Linear risk | 0 / 4 | 1 / 4 | 1 / 4 | 1 / 4 | 1 / 4 |
| OPTICS | Qwen | 0 / 4 | 0 / 4 | 0 / 4 | 0 / 4 | 0 / 4 |
| DBSCAN, coverage only | Linear risk | 0 / 4 | 2 / 4 | 2 / 4 | 3 / 4 | 3 / 4 |
| DBSCAN, metadata only | Linear risk | 0 / 4 | 1 / 4 | 1 / 4 | 2 / 4 | 2 / 4 |

Charging feature extraction yielded 0 on-time detections across all
200 trials. The extraction-to-execution timeline exceeded its
deadline in 200 trials. Adding checkout and build also yielded zero detections.

## Runtime and memory at the 80% budget

Values are medians across the four targets. Memory is the sampled peak RSS for the named timeline.

| Pool | Scorer | Prepared wall (s) | Prepared peak (MiB) | Extraction-to-execution wall (s) | Extraction-to-execution peak (MiB) |
| --- | --- | --- | --- | --- | --- |
| Full pool | Linear risk | 0.621 | 286.0 | 24.134 | 381.5 |
| Full pool | Qwen | 23.998 | 814.2 | 49.998 | 814.2 |
| DBSCAN | Linear risk | 0.654 | 279.3 | 24.138 | 381.5 |
| DBSCAN | Qwen | 23.093 | 814.2 | 49.137 | 814.2 |
| HDBSCAN | Linear risk | 0.622 | 279.0 | 24.135 | 381.5 |
| HDBSCAN | Qwen | 22.843 | 814.2 | 49.970 | 814.2 |
| OPTICS | Linear risk | 0.032 | 234.1 | 24.055 | 381.5 |
| OPTICS | Qwen | 22.188 | 814.2 | 49.237 | 814.2 |
| DBSCAN, coverage only | Linear risk | 0.665 | 279.1 | 24.133 | 381.5 |
| DBSCAN, metadata only | Linear risk | 0.188 | 278.0 | 24.135 | 381.5 |

## Failing outliers at the 80% execution-only deadline

Each partition supplies fixed outlier labels to all four arms in its row. Cells count
on-time failing outliers over the reference failing classes that the partition labeled as outliers.

| Partition | Full-pool linear | Full-pool Qwen | Clustered linear | Clustered Qwen |
| --- | --- | --- | --- | --- |
| DBSCAN | 2 / 2 | 2 / 2 | 2 / 2 | 2 / 2 |
| HDBSCAN | 3 / 4 | 4 / 4 | 3 / 4 | 4 / 4 |
| OPTICS | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |

## Interpretation

At 80%, combined-distance DBSCAN with linear risk detected two of four failing classes
when decision time was charged. Full-pool linear risk detected three. The paired
execution-only comparison yielded three ties and one loss for combined-distance DBSCAN.
HDBSCAN and coverage-only DBSCAN with linear risk matched full-pool linear on each
target at that point. At 20%, both detected two failing classes. Full-pool linear
risk detected one at that deadline.

Full-pool Qwen and HDBSCAN with Qwen each detected four of four at 80% on the
execution-only clock. After model startup and scoring were charged, both delivered
zero on-time detections at every tested budget. Cli-10 supplied a single distinct
model prompt. All Qwen priorities tied on that case, and the linear arms selected
no classes. The execution-only difference on Cli-10 therefore includes the effect
of admitting classes under a uniform priority.

The full extraction-to-execution pipeline missed the budget on this cohort. The
prepared-feature results describe a separate deployment with historical features
already available. These four small faults support a paired comparison and leave
the performance on larger projects open.

## Reproduction

Use the locked project environment to verify the published tables from the saved
live observations. Replay recomputes selection and deadline accounting using the
recorded model scores and JVM completions.

```bash
uv sync --locked --all-groups
uv run --no-sync python -m scripts.run_end_to_end_regression_study replay \
  --verify-published --output-directory results/runs/end-to-end-regression-replay
```

For a new live capture, prepare Defects4J 3.0.1 and the Java 11 environment, the
pinned JUnit, Hamcrest and JaCoCo jars from the earlier Java study, and the local
llama.cpp and Qwen assets.
[Defects4J setup](https://github.com/rjust/defects4j/tree/v3.0.1),
[Java experiment](final-budget-comparison.md), and
[model asset setup](llm-clustering-comparison.md)

Set JAVA_HOME and add its bin directory to PATH. Set D4J to the Defects4J executable,
JAVA_TOOLS to the directory containing junit and jacoco subdirectories, LLAMA_SERVER
to the pinned llama.cpp server and WEIGHTS to the verified GGUF file.

```bash
uv run --no-sync python -m scripts.end_to_end_inputs \
  --defects4j "$D4J" --java-tools "$JAVA_TOOLS" \
  --output-directory results/runs/end-to-end-inputs

uv run --no-sync python -m scripts.run_end_to_end_regression_study capture \
  --inputs-directory results/runs/end-to-end-inputs \
  --defects4j "$D4J" --java-tools "$JAVA_TOOLS" \
  --llama-server "$LLAMA_SERVER" --weights "$WEIGHTS" \
  --output-directory results/runs/end-to-end-live
```

Live timings may vary on subsequent runs. For the reference measurement, the
observations SHA-256 is
`6ab6d19f6f60fd6a0a321be944cc28a5341c2619ff5d69e166e66c1596bf2cc3`.

[Captured observations](../../experiments/end-to-end-regression-study/observations.json.gz)

[Reference summary](../../experiments/end-to-end-regression-study/reference-results.json)
