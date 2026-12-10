# LittleProxy Historical Coverage

## Overview

This procedure reconstructs per-test line coverage from the LittleProxy source
revision `59abde80e8c785fd2c7d21fcd0195f4b18439f00` and its recorded job
`131004893`. The source is three first-parent steps behind target revision
`6d8cdcd7a32c9a7ed51c13140201fbe9018d9aa9`, which is associated with target job
`133623203`. The two jobs map to distinct Travis builds, `131004892` and
`133623202`, respectively.

## Selection boundary

The planner checks commit ancestry, archive identity, and job-to-build and
job-to-commit associations before writing a manifest. Test names, recorded
verdicts, and durations are taken only from the source job. Fully skipped test
classes and classes without source files in the prior revision are counted and
excluded. Tests added only in the target cannot be inferred from this inventory.

The coverage represents a reconstruction from an earlier revision. For this
pair the Travis snapshot does not establish that the source build completed
before the target started, so the provenance marks CI precedence as
`unverified`. The reconstruction does not establish that a coverage artifact
was available during the original CI runs. A verified pre-target comparison
needs independent timing evidence and a coverage availability policy fixed
before evaluation.

## Reproduction

Run the [chronology audit](littleproxy-chronology.md) twice with the same
snapshots, using job `131004893` for the source and `133623203` for the target.
Save their JSON outputs as `source.json` and `target.json` under the replay's
`chronology/` directory. When independently verified CI timestamps are
available, supply that timing export to the target audit before planning.

From the repository root, reuse the archived bare repository to prepare the
replay inputs:

```bash
dataset=data/interim/rtptorrent/1.1
mirror="$dataset/repositories/adamfisk-littleproxy.git"
replay="$dataset/replays/job-131004893/per-test-coverage"
source=59abde80e8c785fd2c7d21fcd0195f4b18439f00
target=6d8cdcd7a32c9a7ed51c13140201fbe9018d9aa9

uv run --no-sync python scripts/prepare_littleproxy_historical_replay.py \
  --rtptorrent data/external/rtptorrent/1.1/rtp-torrent-v11.zip \
  --repository "$mirror" \
  --source-revision "$source" \
  --target-revision "$target" \
  --source-chronology "$replay/chronology/source.json" \
  --target-chronology "$replay/chronology/target.json" \
  --output-directory "$replay/inputs"
```

The planner creates `test-classes.csv` and `provenance.json` in a new directory.
The provenance records the source-job exclusions and hashes of the manifest
and the chronology reports.

Prepare a separate, detached subject checkout. Apply the same Surefire overlay
required by the existing replay runner:

```bash
checkout="$dataset/worktrees/job-131004893"
git clone --shared --no-checkout -- "$mirror" "$checkout"
git -C "$checkout" checkout --detach "$source"

uv run --no-sync python - "$checkout/pom.xml" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
old = b"<argLine>-Xmx1g -XX:MaxPermSize=256m</argLine>"
new = b"<argLine>@{argLine} -Xmx1g -XX:MaxPermSize=256m</argLine>"
text = path.read_bytes()
if text.count(old) != 1:
    raise ValueError("The historical pom.xml does not match the replay overlay")
path.write_bytes(text.replace(old, new, 1))
PY
```

Run the pinned Maven and JaCoCo replay, then publish the checksummed sparse
matrix locally. An interrupted replay can be resumed with the same command;
existing complete cases are validated and reused.

```bash
uv run --no-sync python scripts/replay_rtptorrent_per_test_coverage.py \
  --manifest "$replay/inputs/test-classes.csv" \
  --worktree "$checkout" \
  --output-directory "$replay/runs-v3-tls12" \
  --expected-commit "$source" --job-id job-131004893 --execute

uv run --no-sync python scripts/materialize_rtptorrent_coverage.py \
  --manifest "$replay/inputs/test-classes.csv" \
  --replay-directory "$replay/runs-v3-tls12" \
  --output-directory data/processed/rtptorrent/1.1/job-131004893/per-test-line-coverage-v1 \
  --execute
```

The materializer compares each replay outcome with the corresponding older job
record. Only rows with matching recorded outcomes and nonempty coverage are
materialized.
Keep the historical and [target replay](littleproxy-retrospective.md)
artifacts separate.
