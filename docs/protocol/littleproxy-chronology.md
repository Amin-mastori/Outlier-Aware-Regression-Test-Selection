# LittleProxy Chronology Audit

## Overview

The audit joins RTPTorrent result jobs to TravisTorrent builds by exact job ID
within `adamfisk/LittleProxy`. It reports the coverage of the join, conflicting
listed start values, and the temporal evidence available for constructing
history for the target job. Test verdicts and durations are not used in the audit.

## Evidence contract

| Source | Used for |
| --- | --- |
| RTPTorrent result CSV | Job IDs present in the test results |
| TravisTorrent snapshot | Project, job-to-build mapping, and diagnostic start values |
| Independent CI build-timing export | Observed target start and historical build finishes |

The optional build-timing input is a UTF-8 CSV with a single row per build and
the following fields:

| Field | Requirement |
| --- | --- |
| `build_id` | The Travis build identifier |
| `started_at` | ISO 8601 timestamp with an explicit UTC offset, or blank if unknown |
| `finished_at` | ISO 8601 timestamp with an explicit UTC offset, or blank if unknown |

Pass the origin and version of the timing export using `--timings-source`.
The audit records the supplied source and the SHA-256 of the file. The source
must be checked before supplying it; the audit validates the contents and does
not independently authenticate the provider.

To qualify for history, a matched build must have a known finish strictly
before the verified start of the target build. The target build is always
excluded, including other jobs with the same build ID. The audit never derives
finish time from job IDs, Git dates, or elapsed durations. The
[TravisTorrent schema](https://testroots.github.io/travistorrent-site/page_dataformat/)
describes `gh_build_started_at` as the UTC time of the triggering push. The
[Travis CI build schema](https://developer.travis-ci.com/resource/builds) has
separate `started_at` and `finished_at` fields for the actual build.

## Reproduction

Run the audit from the repository root:

```bash
uv run --no-sync python scripts/audit_rtptorrent_chronology.py \
  --rtptorrent data/external/rtptorrent/1.1/rtp-torrent-v11.zip \
  --member 'rtp-torrent/adamfisk@LittleProxy/adamfisk@LittleProxy.csv' \
  --travistorrent data/external/travistorrent/internet-archive-2017-02-08/travistorrent_8_2_2017.csv.gz \
  --project adamfisk/LittleProxy \
  --target-job 133623203
```

To evaluate eligibility with verified times, repeat the command with
`--build-timings <path-to-csv> --timings-source '<source and version>'`.
The JSON report lists the eligible build IDs. A `null` value for
`eligible_historical_build_ids` means the target start could not be verified.
An empty list means the target start is known and no matched build passed the
completion check.

## Snapshot findings

| Measure | Observed value |
| --- | ---: |
| RTPTorrent jobs | 581 |
| Jobs matched to TravisTorrent | 431 |
| Unmatched jobs | 150 |
| Distinct matched builds | 271 |
| Matched builds with an explicit finish in the supplied evidence | 0 |
| Target job and its matched build | `133623203` / `133623202` |

The 2017-02-08 snapshot identifies the target build. It does not supply a
verified build start or observed completion times for this run, so the audit
does not produce a list of eligible historical builds.

## Interpretation

The audit establishes which historical builds can be joined and which have
usable timing evidence. The prospective experiment also requires a candidate
inventory and coverage known before the target, as specified in the
[data contract](data_contract.md). The [retrospective LittleProxy run](littleproxy-retrospective.md)
uses coverage reconstructed at the target and is a separate pipeline check.
