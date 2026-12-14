# Thesis Reproduction Guide

The package rebuilds the published equal-budget comparison and DBSCAN outlier
sensitivity study from recorded experimental inputs. It also documents how to
collect fresh benchmark observations.

## Reproduce the published results

Open the repository in a Linux checkout or a GitHub Codespace. Use Python
`3.12` and uv `0.12.6`. Run the following from the repository root.

```bash
uv sync --locked --all-groups
uv run --no-sync python -m scripts.reproduce_thesis replay \
  --verify-published \
  --output-directory results/runs/thesis-reproduction-v1
```

Choose a fresh output directory for each invocation. The replay verifies the
complete saved selection plans for the nine equal-budget targets and compares
their recalculated metrics with the published results. It also checks the
300 published sensitivity cells from 15 cases, 20 parameter settings, and
five deadlines. Each sensitivity case uses both outlier policies.

| Generated output | Contents |
| --- | --- |
| `tables.md` | Ready-to-read thesis tables |
| `equal-budget-metrics.json` | All equal-budget method and deadline measures |
| `dbscan-sensitivity.csv` | Paired sensitivity counts, cluster counts, and known-prefix denominators |
| `figures/` | Three PNG figures rendered from the recalculated measures |
| `verification.json` | Input checksum, numerical library versions, and replay counts |

The checked-in results are ready to use.
[Reference tables](../../experiments/thesis-reproduction/tables.md).
[Full equal-budget measures](../../experiments/final-budget-comparison/reference-results.json).
[Full sensitivity measures](../../experiments/dbscan-outlier-sensitivity/reference-results.csv).

[Equal-budget comparison figure](../../experiments/thesis-reproduction/figures/cli-equal-budgets.png).
[Outlier ablation figure](../../experiments/thesis-reproduction/figures/cli-outlier-ablation.png).
[DBSCAN parameter grid figure](../../experiments/thesis-reproduction/figures/cli-dbscan-sensitivity.png).

## Reference evidence

The compressed input contains the selection-time features, deadlines, and
recorded candidate-class durations and outcomes for the reference cases.
Coverage is encoded as counts of executable lines with the same test
membership. The replay expands those counts into anonymous coverage columns
and checks that the original selectors make the same decisions. Production
file names and line positions are used during the upstream feature extraction.

The exact replay uses the three Defects4J Cli faults and six held-out
LittleProxy targets from the final comparison. It adds the six earlier
LittleProxy failure-bearing jobs for the sensitivity study. Unknown
deadline prefixes remain unknown in the recalculated metrics.
[Reference input](../../experiments/thesis-reproduction/reference-inputs.json.gz).
[Final comparison protocol](final-budget-comparison.md).
[Outlier sensitivity protocol](dbscan-outlier-sensitivity.md).

The benchmark sources are Defects4J 3.0.1 and RTPTorrent 1.1. The original
RTPTorrent archive, published by Toni Mattis, Patrick Rein, Falco Dürsch, and
Robert Hirschfeld, is available in Zenodo. The repository records its source
and member checksums.
[Defects4J v3.0.1](https://github.com/rjust/defects4j/tree/v3.0.1).
[RTPTorrent 1.1 (DOI 10.5281/zenodo.4046180)](https://zenodo.org/records/4046180).
[Archived-data plan](../../experiments/final-budget-comparison/plan.json).

## Collect fresh benchmark observations

Use a Codespace for upstream collection. The complete RTPTorrent archive is
approximately 5 GB. The published-results check above runs from the
checked-in numeric evidence.

### Defects4J Cli

Set up a Java 11 environment with Git, Subversion, Perl, and cpanminus.
Initialize the pinned Defects4J release according to its installation
instructions. The existing runner verifies the Defects4J commit and the four
Java tool JAR digests recorded in the experiment plan.
[Defects4J setup instructions](https://github.com/rjust/defects4j/tree/v3.0.1#setting-up-defects4j).
[Tool digests](../../experiments/final-budget-comparison/plan.json).

In an Ubuntu Codespace, set `JAVA_HOME` to the installed Java 11 location.
Initialize Defects4J and download the pinned tools.

```bash
export JAVA_HOME=/usr/lib/jvm/java-11-openjdk-amd64
export PATH="$JAVA_HOME/bin:$PATH"
export TZ=America/Los_Angeles

d4j_root="$HOME/.cache/defects4j/v3.0.1"
mkdir -p "$(dirname "$d4j_root")"
git clone --branch v3.0.1 --depth 1 https://github.com/rjust/defects4j.git "$d4j_root"
(cd "$d4j_root" && cpanm --installdeps . && ./init.sh)

tools=data/external/final-budget-comparison
maven=https://repo.maven.apache.org/maven2
mkdir -p "$tools/junit" "$tools/jacoco"

curl -fsSL "$maven/junit/junit/4.13.2/junit-4.13.2.jar" \
  -o "$tools/junit/junit-4.13.2.jar"
curl -fsSL "$maven/org/hamcrest/hamcrest-core/1.3/hamcrest-core-1.3.jar" \
  -o "$tools/junit/hamcrest-core-1.3.jar"
curl -fsSL "$maven/org/jacoco/org.jacoco.agent/0.8.13/org.jacoco.agent-0.8.13-runtime.jar" \
  -o "$tools/jacoco/org.jacoco.agent-0.8.13-runtime.jar"
curl -fsSL "$maven/org/jacoco/org.jacoco.cli/0.8.13/org.jacoco.cli-0.8.13-nodeps.jar" \
  -o "$tools/jacoco/org.jacoco.cli-0.8.13-nodeps.jar"

d4j="$d4j_root/framework/bin/defects4j"
cli_run=data/interim/defects4j/cli-budget-fresh
uv run --no-sync python -m scripts.run_defects4j_cli_comparison \
  --defects4j "$d4j" \
  --java-tools "$tools" \
  --output-directory "$cli_run"
```

The Cli runner rebuilds the historical parents, checks the buggy suite
against the Defects4J triggers, and measures class durations in fresh JVM
processes. The new duration samples define the deadlines and selection
costs for that collection.

### LittleProxy

Download RTPTorrent 1.1 from Zenodo as shown below, then prepare the archived
Git repository and the job `13866780` per-test coverage and manifest. The
chronology and six-target input-preparation procedure records the pinned
source revision, archive hashes, and Maven/JaCoCo commands.
[LittleProxy chronology](littleproxy-chronology.md).
[Six-target input preparation](littleproxy-relevance-new-failure-targets.md).

Build the P90 profiles and the relevance-per-second reference plans before
running the holdout. Complete both the `freeze` and `evaluate` steps of each
linked protocol. The package uses the resulting `littleproxy-relevance-per-second-v1`
directory as its earlier failure-bearing reference.
[P90 duration reassessment](littleproxy-failure-p90.md).
[Relevance-per-second commands](littleproxy-relevance-per-second.md).

Download the original archive to the path used by the linked protocols.

```bash
archive=data/external/rtptorrent/1.1/rtp-torrent-v11.zip
mkdir -p "$(dirname "$archive")"
curl --fail --location --retry 3 --continue-at - \
  --output "$archive" \
  https://zenodo.org/records/4046180/files/rtp-torrent-v11.zip
```

After preparing the reference outputs and coverage, run the held-out
comparison. The runner checks the archived members against the plan.

```bash
root=data/interim/rtptorrent/1.1
inputs="$root/replays/job-13866780/per-test-coverage/inputs"
archive=data/external/rtptorrent/1.1/rtp-torrent-v11.zip
coverage=data/processed/rtptorrent/1.1/job-13866780/per-test-line-coverage-v1
manifest="$inputs/test-classes.csv"
lp_reference=results/runs/littleproxy-relevance-per-second-v1
lp_run=results/runs/littleproxy-holdout-fresh

uv run --no-sync python -m scripts.run_littleproxy_holdout_comparison \
  --archive "$archive" \
  --repository "$root/repositories/adamfisk-littleproxy.git" \
  --coverage "$coverage" \
  --manifest "$manifest" \
  --reference-directory "$lp_reference" \
  --output-directory "$lp_run"
```

### Build a replay package from the fresh runs

Run these commands in the same shell after completing the collection. The
fresh replay builds its own tables and figures from its measured inputs.

```bash
fresh_inputs=results/runs/thesis-fresh-inputs.json.gz
uv run --no-sync python -m scripts.reproduce_thesis capture \
  --defects4j-run "$cli_run" \
  --littleproxy-holdout "$lp_run" \
  --littleproxy-reference "$lp_reference" \
  --coverage "$coverage" \
  --manifest "$manifest" \
  --rtptorrent "$archive" \
  --output-file "$fresh_inputs"

uv run --no-sync python -m scripts.reproduce_thesis replay \
  --inputs "$fresh_inputs" \
  --output-directory results/runs/thesis-reproduction-fresh
```

## Verification record

Two independent runs from the reference inputs reproduced the nine case-level
selection digests, all equal-budget metrics, all 300 DBSCAN sensitivity
cells, and the published tables. The three PNG files from those runs also
matched byte for byte in the same environment.

The fresh Codespace check rebuilt all three Cli targets and confirmed their
four triggering test classes. Native DBSCAN again completed 0, 2, 3, 3, and
3 failing classes at the 10%, 20%, 30%, 50%, and 80% deadlines. Runtime
measurements changed some baseline counts. At 50%, for example, full-pool
knapsack completed two failing classes in the fresh run and three in the
reference run.

Replaying the six LittleProxy holdout jobs from the archived observations
matched all six selection plans, all six evaluations, and the summary
byte for byte. The earlier LittleProxy cohort used its recorded executions.
The new observations also passed capture and replay with all 15 cases.

The repository CI performs the published-results replay in a fresh checkout
with the locked Python dependencies.
