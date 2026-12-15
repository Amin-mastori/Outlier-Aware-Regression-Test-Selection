# Full-Pool, Density, and Local LLM Test Selection

This study isolates the candidate gate and the priority scorer under the
same five test execution deadlines. It extends the earlier matched density
comparison with the same archived targets and a locally executed coding LLM.
[Earlier comparison](density-clustering-comparison.md).

## Selection protocol

Each scorer runs on the full candidate pool and on the same medoid-and-outlier
pools from DBSCAN, HDBSCAN, and OPTICS. All arms use the same estimated costs
and knapsack solver. The linear score equally weights the bounded historical
failure frequency, failure recency, and change relevance. Qwen receives those
same three values, rounded to six decimal places, in an identifier-free prompt.
The binary priority score is the model's conditional probability of digit 1
given the two priority digits. The solver uses it as a relative priority.
Prompts are deduplicated within each target.

The capture ran Qwen2.5-Coder-0.5B-Instruct Q4_K_M with llama.cpp b13304 on
two CPU threads inside the private Codespace. Test names, source text, current
outcomes, and noise labels are excluded from the prompts. The model and runtime
checksums and experimental axes are recorded in the plan.
[Model card](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF) and
[pinned runtime](https://github.com/ggml-org/llama.cpp/releases/tag/b13304).

The frozen comparison covers 15 targets, 235 candidate-class
occurrences, 86 distinct model requests across those targets, and
750 budgeted selections. On 8 targets, the model supplied
the same score to all candidates. Selections use pre-target inputs. Recorded
outcomes and actual durations determine detections during the replay.

## Failing classes that completed within the execution deadline

Cells show completed failing classes over reference failing classes. The
three Cli targets represent three distinct benchmark faults and four failing
classes. LittleProxy counts are class and revision instances. The six other
LittleProxy holdout targets have zero recorded failures, so their recall is
undefined. The JSON summary includes selected recall, known deadline counts,
and the number of targets with at least one failure completed.

| Cohort | Pool | Score | 10% | 20% | 30% | 50% | 80% |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Defects4J Cli | Full pool | Linear risk | 0 / 4 | 1 / 4 | 2 / 4 | 3 / 4 | 4 / 4 |
| Defects4J Cli | Full pool | Qwen | 0 / 4 | 2 / 4 | 1 / 4 | 3 / 4 | 4 / 4 |
| Defects4J Cli | DBSCAN | Linear risk | 0 / 4 | 2 / 4 | 3 / 4 | 3 / 4 | 3 / 4 |
| Defects4J Cli | DBSCAN | Qwen | 0 / 4 | 3 / 4 | 2 / 4 | 3 / 4 | 3 / 4 |
| Defects4J Cli | HDBSCAN | Linear risk | 0 / 4 | 2 / 4 | 2 / 4 | 2 / 4 | 2 / 4 |
| Defects4J Cli | HDBSCAN | Qwen | 0 / 4 | 2 / 4 | 1 / 4 | 2 / 4 | 2 / 4 |
| Defects4J Cli | OPTICS | Linear risk | 0 / 4 | 1 / 4 | 1 / 4 | 1 / 4 | 2 / 4 |
| Defects4J Cli | OPTICS | Qwen | 0 / 4 | 2 / 4 | 1 / 4 | 2 / 4 | 2 / 4 |
| LittleProxy failure cohort | Full pool | Linear risk | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | Full pool | Qwen | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | DBSCAN | Linear risk | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | DBSCAN | Qwen | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | HDBSCAN | Linear risk | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | HDBSCAN | Qwen | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | OPTICS | Linear risk | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | OPTICS | Qwen | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |

Defects4J Cli at 30% had a paired change of +1 failing class instances for DBSCAN Linear risk compared with Full pool Linear risk, with 1 wins, 2 ties, and 0 losses.
Defects4J Cli at 80% had a paired change of -1 failing class instances for DBSCAN Linear risk compared with Full pool Linear risk, with 0 wins, 2 ties, and 1 losses.
Defects4J Cli at 30% had a paired change of -1 failing class instances for Full pool Qwen compared with Full pool Linear risk, with 1 wins, 0 ties, and 2 losses.
Defects4J Cli at 80% had a paired change of +0 failing class instances for Full pool Qwen compared with Full pool Linear risk, with 0 wins, 3 ties, and 0 losses.
The target is the unit of pairing. Repeated budgets on a target share the same
outcomes.

## Failing outliers at the 80% budget

All four arms in a row use the same outlier labels for scoring after selection.
Cells show completed failing outliers over recorded failing outliers, followed
by all completed outliers in parentheses. A zero denominator indicates the
partition did not label any recorded failing class as noise in that cohort.

| Cohort | Noise definition | Full-pool linear | Full-pool Qwen | Clustered linear | Clustered Qwen |
| --- | --- | ---: | ---: | ---: | ---: |
| Defects4J Cli | DBSCAN | 3 / 3 (12) | 3 / 3 (21) | 3 / 3 (16) | 3 / 3 (28) |
| Defects4J Cli | HDBSCAN | 2 / 2 (6) | 2 / 2 (18) | 2 / 2 (6) | 2 / 2 (18) |
| Defects4J Cli | OPTICS | 2 / 2 (10) | 2 / 2 (10) | 2 / 2 (10) | 2 / 2 (17) |
| LittleProxy failure cohort | DBSCAN | 0 / 0 (0) | 0 / 0 (11) | 0 / 0 (0) | 0 / 0 (12) |
| LittleProxy failure cohort | HDBSCAN | 0 / 6 (2) | 0 / 6 (48) | 0 / 6 (4) | 0 / 6 (50) |
| LittleProxy failure cohort | OPTICS | 0 / 0 (2) | 0 / 0 (3) | 0 / 0 (4) | 0 / 0 (5) |

The LittleProxy HDBSCAN pool ran many more outliers under Qwen scoring.
Both scoring policies missed the six recorded failing outliers in that pool.
On 5
of the six failure-cohort targets, every candidate shared the same model prompt.
A uniform positive score makes the solver favor the number of admitted tests.

## Distance representation with fixed DBSCAN and linear risk

Coverage-only Jaccard, metadata-only distance, and the published combined
distance use the same DBSCAN settings, nomination rule, scorer, and budgets.
The table therefore shows the effect of replacing the distance at the fixed
settings. The paired results include target-level wins, ties, losses, and
recall deltas for each representation.

| Cohort | Distance | 10% | 20% | 30% | 50% | 80% |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Defects4J Cli | Combined | 0 / 4 | 2 / 4 | 3 / 4 | 3 / 4 | 3 / 4 |
| Defects4J Cli | Coverage only | 0 / 4 | 1 / 4 | 1 / 4 | 2 / 4 | 3 / 4 |
| Defects4J Cli | Metadata only | 0 / 4 | 2 / 4 | 2 / 4 | 2 / 4 | 2 / 4 |
| LittleProxy failure cohort | Combined | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | Coverage only | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |
| LittleProxy failure cohort | Metadata only | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 | 0 / 7 |

## Decision cost and coverage at the 80% budget

Decision time includes transforming the available metadata, scoring,
distance computation and nomination when applicable, and running the
knapsack solver. Each non-inference component uses the median of seven
timings per target and method. The real model capture supplies elapsed
per-target request time. Model startup is measured separately.

The charged-deadline column subtracts measured post-feature decision time
from the original deadline and then replays the saved order without
repacking it. The recorded test seconds cover the entire selected subset.
Coverage overlap is repeated coverage memberships divided by total
memberships of the selected subsets. Distinct coverage sums unique historical lines within each target.

| Cohort | Pool | Score | Median decision (s) | Execution-only detections | Decision charged | Mean recorded test seconds | Coverage overlap | Distinct lines |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Defects4J Cli | Full pool | Linear risk | 0.0054 | 4 / 4 | 4 / 4 | 1.651 | 72.7% | 1914 |
| Defects4J Cli | Full pool | Qwen | 18.7288 | 4 / 4 | 0 / 4 | 2.200 | 78.1% | 1855 |
| Defects4J Cli | DBSCAN | Linear risk | 0.0029 | 3 / 4 | 3 / 4 | 0.961 | 50.0% | 1735 |
| Defects4J Cli | DBSCAN | Qwen | 18.7123 | 3 / 4 | 0 / 4 | 1.601 | 64.2% | 1777 |
| Defects4J Cli | HDBSCAN | Linear risk | 0.0017 | 2 / 4 | 2 / 4 | 0.462 | 25.4% | 1304 |
| Defects4J Cli | HDBSCAN | Qwen | 18.7090 | 2 / 4 | 0 / 4 | 1.108 | 60.8% | 1459 |
| Defects4J Cli | OPTICS | Linear risk | 0.0109 | 2 / 4 | 2 / 4 | 0.707 | 48.3% | 1418 |
| Defects4J Cli | OPTICS | Qwen | 18.7193 | 2 / 4 | 0 / 4 | 1.149 | 57.9% | 1592 |
| LittleProxy failure cohort | Full pool | Linear risk | 0.0004 | 0 / 7 | 0 / 7 | 20.196 | 82.7% | 1158 |
| LittleProxy failure cohort | Full pool | Qwen | 1.4905 | 0 / 7 | 0 / 7 | 98.984 | 82.4% | 6884 |
| LittleProxy failure cohort | DBSCAN | Linear risk | 0.0019 | 0 / 7 | 0 / 7 | 3.497 | 0.0% | 968 |
| LittleProxy failure cohort | DBSCAN | Qwen | 1.4914 | 0 / 7 | 0 / 7 | 18.237 | 2.7% | 5808 |
| LittleProxy failure cohort | HDBSCAN | Linear risk | 0.0017 | 0 / 7 | 0 / 7 | 19.782 | 78.1% | 1172 |
| LittleProxy failure cohort | HDBSCAN | Qwen | 1.4917 | 0 / 7 | 0 / 7 | 98.646 | 81.7% | 6887 |
| LittleProxy failure cohort | OPTICS | Linear risk | 0.0087 | 0 / 7 | 0 / 7 | 19.782 | 78.1% | 1172 |
| LittleProxy failure cohort | OPTICS | Qwen | 1.4982 | 0 / 7 | 0 / 7 | 34.522 | 41.2% | 6012 |

The model server took 0.651 seconds to start and reached a peak
resident size of 584.5 MiB. The median per-target capture took
1.832 seconds. Model loading is excluded from the warm-server
decision column. The measurement starts from existing feature records and
uses archived test times for execution. Qwen matched full-pool linear risk in
Cli execution-only recall at 80%, then spent the available deadline on scoring
on each Cli target. Raw coverage collection, history
construction, and scaling to larger candidate pools require further measurement.

## Reproduction

Use the locked project environment to replay the reference scores and failures.

```bash
uv sync --locked --all-groups
uv run --no-sync python -m scripts.run_llm_clustering_comparison replay \
  --verify-published --output-directory results/runs/llm-clustering-comparison
```

The CPU capture below runs in an x86-64 Ubuntu Codespace. Download and
verify the two public assets in the Codespace before starting the capture.

```bash
assets=results/runs/llm-assets
mkdir -p "$assets/runtime"
curl -fL 'https://github.com/ggml-org/llama.cpp/releases/download/b13304/llama-b13304-bin-ubuntu-x64.tar.gz' \
  -o "$assets/llama.tar.gz"
printf '%s  %s\n' 'd7de277f65d7238fd8751d9e784e20a87e6db1b2c89204f0d042378ad310c805' "$assets/llama.tar.gz" | sha256sum --check
tar -xzf "$assets/llama.tar.gz" -C "$assets/runtime"
LLAMA_SERVER="$PWD/$assets/runtime/llama-b13304/llama-server"

QWEN_GGUF="$PWD/$assets/qwen2.5-coder-0.5b-instruct-q4_k_m.gguf"
curl -fL 'https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF/resolve/bf1da6ca8f02b444067db175f02a14e74f49c5c0/qwen2.5-coder-0.5b-instruct-q4_k_m.gguf?download=true' \
  -o "$QWEN_GGUF"
printf '%s  %s\n' '1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32' "$QWEN_GGUF" | sha256sum --check
```

Run the local model and score its selections with the archived outcomes.
Two separate model runs in the same environment produced byte-identical
score files.

```bash
uv run --no-sync python -m scripts.run_llm_clustering_comparison capture \
  --llama-server "$LLAMA_SERVER" --weights "$QWEN_GGUF" \
  --output-directory results/runs/llm-capture
uv run --no-sync python -m scripts.run_llm_clustering_comparison replay \
  --scores results/runs/llm-capture/llm-scores.json \
  --inference-timing results/runs/llm-capture/inference-timing.json \
  --output-directory results/runs/llm-fresh-replay
```

The numerical reference uses the captured scores and can be verified without
model weights. Timing is hardware dependent. Findings apply to the observed
targets, prompt, and configurations. Independent failure-bearing revisions
are needed to assess generalization.
[Plan](../../experiments/llm-clustering-comparison/plan.json) ·
[Reference results](../../experiments/llm-clustering-comparison/reference-results.json) ·
[Timing measurements](../../experiments/llm-clustering-comparison/reference-timing.json).
