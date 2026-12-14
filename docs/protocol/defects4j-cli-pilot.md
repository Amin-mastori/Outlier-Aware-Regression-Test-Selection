# Defects4J Cli Feasibility Pilot

## Objective

Check whether the experiment can reproduce documented failures in Apache Commons CLI and collect
paired per-method verdicts, timing samples, and line coverage. The cohort covers three active
Defects4J bugs locked to `3.0.1`. [Pilot cohort](../../experiments/defects4j-cli-pilot/cohort.json)
and [Defects4J Cli catalog](https://github.com/rjust/defects4j/blob/v3.0.1/framework/projects/Cli/active-bugs.csv).

## Procedure

1. Check out the buggy and fixed revisions for each benchmark ID.
2. Run the full developer suite on both revisions. Require the buggy failures to equal the
   benchmark trigger list and the fixed suite to pass.
3. Run each triggering method and the first common passing method in lexicographic order
   from outside the trigger classes. Collect wall-clock samples for the individual
   Defects4J test commands on both revisions.
4. Collect Cobertura line coverage for each method on the fixed revision. Supply the list
   of classes from the compiled production bytecode to Defects4J.

## Reference Run

The runner completed in the private project Codespace with `openjdk version "11.0.33.1" 2026-11-17`.
Defects4J was pinned to `6d54320e0db5a357f9ab38a8e4d2e5aead7e1c09`, the runner was recorded at `eb7c068d27bec6d322c9accfdc19b102f3ed2bcb`,
and subprocesses used `America/Los_Angeles`.

| Defects4J ID | Issue | Suite methods (buggy / fixed) | Failing methods (buggy / fixed) | Fixed production classes supplied |
| --- | --- | ---: | ---: | ---: |
| `Cli-1` | `CLI-13` | 94 / 94 | 1 / 0 | 22 |
| `Cli-2` | `CLI-51` | 95 / 95 | 1 / 0 | 22 |
| `Cli-9` | `CLI-149` | 110 / 110 | 2 / 0 | 22 |

| Defects4J ID | Role | Test method | Verdict (buggy / fixed) | Fixed classes hit | Fixed lines hit / instrumented | Wall seconds (buggy / fixed) |
| --- | --- | --- | --- | ---: | ---: | ---: |
| `Cli-1` | trigger | `org.apache.commons.cli.bug.BugCLI13Test::testCLI13` | failed / passed | 8 | 207 / 852 | 1.616 / 1.574 |
| `Cli-1` | control | `org.apache.commons.cli.ApplicationTest::testAnt` | passed / passed | 8 | 225 / 852 | 1.602 / 2.809 |
| `Cli-2` | trigger | `org.apache.commons.cli.bug.BugCLI51Test::test` | failed / passed | 8 | 205 / 852 | 1.578 / 1.724 |
| `Cli-2` | control | `org.apache.commons.cli.ApplicationTest::testAnt` | passed / passed | 8 | 225 / 852 | 1.578 / 2.959 |
| `Cli-9` | trigger | `org.apache.commons.cli.OptionsTest::testMissingOptionsException` | failed / passed | 9 | 133 / 879 | 1.750 / 1.585 |
| `Cli-9` | trigger | `org.apache.commons.cli.ParseRequiredTest::testMissingRequiredOptions` | failed / passed | 10 | 200 / 879 | 1.719 / 2.806 |
| `Cli-9` | control | `org.apache.commons.cli.ApplicationTest::testAnt` | passed / passed | 8 | 239 / 879 | 1.747 / 2.925 |

The paired suites reproduced all 4 expected triggering methods. All
3 passing controls succeeded on both revisions. The runner retained
7 per-method fixed-revision coverage reports and the associated test logs.
The reference summary at `data/interim/defects4j/cli-pilot-v1-rerun/summary.json` had SHA-256 `b5cb34389df80b171245290fe89909e64471cb4d097b5c7e65b13c852c746a7b`.

## Interpretation

The paired verdicts confirm that these benchmark cases can supply labels for a controlled
evaluation. The cohort was chosen for this feasibility check and includes methods already
known to trigger each bug. Coverage was measured after the repair and serves as offline
reference data. Wall-clock samples include the Defects4J invocation, JVM startup, and
build overhead. Each method and revision has one timing sample.

A budgeted comparison of the selector and baselines requires a candidate inventory with
timing estimates and coverage available before targeting the buggy revision. That evaluation
can use the paired verdicts here to check which failures the selected tests expose.

## Reproduction

Initialize the pinned Defects4J release according to its installation instructions and
use Java 11. From the repository root, run the pilot with a fresh output directory.
[Defects4J 3.0.1 setup](https://github.com/rjust/defects4j/tree/v3.0.1).

```bash
export JAVA_HOME=/path/to/jdk-11
export PATH="$JAVA_HOME/bin:/path/to/defects4j/framework/bin:$PATH"

uv sync --locked --all-groups
uv run --no-sync python -m scripts.run_defects4j_cli_pilot \
    --output-directory data/interim/defects4j/cli-pilot-v1
```

The output includes the run summary, paired checkouts, test inventories, verdict logs, and
coverage XML under the chosen directory. Timing values and the summary digest vary with each run.
