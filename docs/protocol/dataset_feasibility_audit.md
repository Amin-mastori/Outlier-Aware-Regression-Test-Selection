# Dataset Feasibility Audit

## Status

This document records the preliminary feasibility assessment of candidate
datasets for evaluating the outlier-aware DBSCAN regression-test-selection
method.

The current assessment is based on primary dataset descriptions,
replication-package documentation, published schemas, and the existing
experimental data contract.

A candidate is not accepted for final evaluation until its downloaded
artifact, license, checksum, schema, and sample records have been inspected.

## Purpose

The proposed method requires more than test verdicts. A complete evaluation
unit may require:

- chronological builds or revisions;
- stable test identifiers;
- test-level historical executions and failures;
- test-level historical execution durations;
- historical or otherwise leakage-safe coverage profiles;
- changed program entities;
- change-impact information;
- target-build outcomes kept separate from selection inputs;
- fault or failure ground truth;
- reproducible acquisition and transformation procedures.

No unavailable field may be silently reconstructed from target-build outcomes.

## Assessment states

| State | Meaning |
|---|---|
| `Pass` | Direct evidence currently satisfies the requirement |
| `Conditional` | Potentially usable after an explicit derivation or validation step |
| `Gap` | The described dataset does not provide the requirement |
| `Unknown` | The downloaded artifact or schema must be inspected |
| `Rejected` | The candidate violates a mandatory experimental requirement |
| `Not applicable` | The requirement does not apply to the candidate's assigned role |

## Mandatory evidence gates

| Gate | Requirement |
|---|---|
| `G1` | Public provenance, version, acquisition date, checksum, and usable license |
| `G2` | Deterministic chronological ordering of builds or revisions |
| `G3` | Stable and unique test identifiers within each evaluation unit |
| `G4` | Test-level execution verdicts |
| `G5` | Positive test-level execution durations or a reproducible estimator |
| `G6` | Historical executions and failures available before the target revision |
| `G7` | Binary test-to-entity coverage with revision provenance |
| `G8` | Changed entities or a reproducible change-impact derivation |
| `G9` | Explicit fault identifiers or a clearly labelled failure proxy |
| `G10` | Target outcomes separable from selection-time inputs |
| `G11` | Sufficient failure-bearing evaluation units for meaningful analysis |
| `G12` | Reproducible extraction, validation, and preprocessing commands |

## Candidate roles

The evaluation is divided into complementary tracks because no candidate is
currently known to satisfy every requirement alone.

### Controlled real-fault track

Defects4J 3.x is the candidate for controlled evaluation using reproducible
real faults.

Relevant evidence includes:

- buggy and fixed revisions;
- triggering tests;
- modified classes;
- relevant tests;
- test-execution facilities;
- reproducible coverage collection;
- explicit real-bug identifiers.

Limitations include:

- no natural longitudinal CI history for the isolated faults;
- no native historical failure-frequency sequence for every target;
- no native historical duration sequence equivalent to a production CI log;
- broken and flaky tests are excluded by the maintainers.

Defects4J must not be presented as an industrial CI dataset or a flaky-test
benchmark.

Pilot projects remain:

- `Cli`;
- `Time`;
- `Jsoup`;
- `Lang`.

Source:

- <https://github.com/rjust/defects4j>

### Longitudinal open-source CI track

RTPTorrent 1.1 has been acquired and accepted for the longitudinal
open-source CI track. It is a real-world dataset derived from TravisTorrent
and GHTorrent, but it is not an industrial dataset.

The acquired artifact is:

- filename: `rtp-torrent-v11.zip`;
- size: `5,016,963,482` bytes;
- MD5: `1f7fa822b0cf155bd007a94d1a24a336`;
- SHA-256:
  `bff52563d75aee2f4bab9693188cdefbfd887dc4bcf63395d49eaff1ecf7b6c1`;
- ZIP members: `2,883`;
- integrity status: passed;
- archived README SHA-256:
  `1952297caf9c51102b3abbd138abf1359b58465906901ddafdfa4ae998d5c458`.

The archived README confirms:

- version `1.1`, dated 2020-09-23;
- Java test-class identifiers;
- test duration in seconds;
- failures, errors, skips, and executed method counts;
- job-to-commit mappings;
- commit-to-changed-file mappings;
- untreated and retrospectively reprioritized baselines.

The README does not declare a license identifier, and the archive contains no
separate license member. The license therefore remains unresolved and must be
verified before redistribution.

#### LittleProxy artifact findings

The `adamfisk@LittleProxy` pilot contains:

- `15,799` raw execution rows;
- `581` distinct Travis jobs;
- `52` distinct Java test classes in the raw data;
- `77` failure-bearing raw jobs;
- `62` failure-bearing target jobs with valid commit mappings;
- `48` distinct test classes in the untreated target baseline;
- `68` distinct target commits;
- complete commit resolution in the archived bare Git repository;
- `181` target patch rows, reduced to `176` unique commit-path pairs after
  removing `5` duplicates;
- `59` distinct changed paths;
- no empty target change sets.

The untreated baseline is exactly the intersection of failure-bearing raw jobs
and jobs having at least one valid commit mapping. It is therefore an
outcome-selected evaluation sample, not an unbiased population of all CI jobs.
Target outcomes may be used for evaluation but must never construct selection
features, tune parameters, or set thresholds.

The archived repository is a valid bare repository. Full object verification
passed for `13,563` objects, and all `68` target commits resolve as commit
objects. Seven targets involve merge commits.

Changed paths follow first-parent semantics. Sixty-six commits matched direct
first-parent path sets without rename normalization. The remaining two
differences were explained by Git renames for which RTPTorrent retained the
destination path but omitted the source path. Dataset-native experiments must
deduplicate commit-path pairs and preserve this contract. A repository-derived
first-parent sensitivity variant may additionally retain explicit
rename/delete information.

No CSV header among all `275` CSV members contains an explicit start, finish,
date, time, or timestamp column. Build and job identifiers provide ordering
signals but are not substitutes for strict completion timestamps. The archived
README also warns that jobs sharing a build ID may execute concurrently and
must not be treated as completed history for one another.

The artifact does not contain binary test-to-code coverage or independent
fault identifiers. Coverage must be produced through a controlled historical
replay before the complete coverage-aware method can be evaluated. Recorded
test failures must be labelled as failure proxies rather than independently
verified faults.

Two exact commits are each reused by two targets. One repeated-commit group has
different verdict vectors, and both groups have different duration vectors.
These targets are dependent observations and may reflect environment or flaky
behavior; grouped sensitivity analysis is required.

The machine-readable audit record is stored in
`configs/datasets/rtptorrent_littleproxy.yaml`.

Sources:

- <https://zenodo.org/records/4046180>
- <https://doi.org/10.1145/3379597.3387458>

### Industrial-history track

The NEUTRON replication package is the candidate for external validation
using industrial test-execution history.

Its described datasets include:

- ABB Paint Control;
- ABB IOF/ROL;
- Google Shared Dataset of Test Suite Results.

Published evidence includes:

- more than 300 CI cycles per dataset;
- stable test-case identifiers in the transformed matrices;
- pass/fail verdicts;
- execution duration;
- execution counts;
- historical failure rates.

The described transformed data does not provide:

- binary code-coverage profiles;
- changed program entities;
- test-to-change mappings;
- independently mapped real-fault identifiers.

The published fault matrix treats a test that has failed as detecting one
unique proxy fault. Such values must be labelled as failure proxies and must
not be presented as independently verified real faults.

The ABB datasets may support industrial external-validity analysis,
history-based baselines, budget experiments, and restricted ablations. They
cannot support the complete coverage-and-change-aware primary method unless
the missing information is obtained from an authoritative source.

Source:

- <https://figshare.com/articles/dataset/Neural_Network-based_Test_Case_Prioritization_in_Continuous_Integration_NEUTRON-Dataset/23727300>

## Preliminary capability matrix

| Requirement | Defects4J 3.x | RTPTorrent 1.1 | ABB/NEUTRON |
|---|---|---|---|
| Controlled real faults | `Pass` | `Gap`; failure proxy only | `Gap` |
| Longitudinal CI sequence | `Gap` | `Pass` | `Pass` |
| Industrial provenance | `Not applicable` | `Not applicable` | `Pass` for ABB datasets |
| Test-level verdicts | `Pass` | `Pass` at test-class level | `Pass` |
| Historical failure sequence | `Conditional` | `Pass` with temporal constraints | `Pass` |
| Test-level durations | `Conditional` | `Pass` with zero-value cleaning | `Pass` |
| Binary coverage profiles | `Conditional` | `Gap`; replay required | `Gap` |
| Changed-entity information | `Pass` for fault-fix revisions | `Pass` for file paths | `Gap` |
| Stable test identifiers | `Pass` | `Pass` for LittleProxy class-level pilot | `Pass` |
| Explicit fault mapping | `Pass` | `Gap`; failure proxy only | `Gap`; proxy only |
| Explicit CI timestamps | `Not applicable` | `Gap` | `Conditional` |
| Flaky-test information | `Rejected` for flaky analysis | `No labels`; repeated-run signals only | `Unknown` |
| Artifact license verified | `Conditional` | `Unresolved` | `Unknown` |
| Complete primary method | `Conditional` | `Blocked pending enrichment` | `Gap` |

## Provisional evaluation design

### Track A: controlled real-fault evaluation

Use Defects4J to evaluate:

- coverage-based similarity;
- clustering behavior;
- structural outliers;
- triggering-test retention;
- fault recall;
- NAPFD and APFDc where the required inputs are available;
- sensitivity to DBSCAN and distance parameters.

Any coverage collected from the target revision must be labelled as an
offline oracle unless it could have been available before selection.

### Track B: longitudinal CI evaluation

Use RTPTorrent to evaluate:

- historical failure rate;
- failure recency under an explicitly declared ordering policy;
- duration estimation;
- time-budget behavior;
- failure detection over repeated target builds;
- temporal stability;
- decision overhead.

LittleProxy is accepted for the longitudinal and history-based tracks. It is
not yet eligible for the complete primary method because binary coverage and
strict CI completion timestamps are absent.

The `62` untreated baseline jobs are failure-bearing evaluation targets.
General-population conclusions must use the broader raw job history rather than
presenting this target subset as representative of all builds.

Strict leakage-safe chronology requires either authoritative external Travis
timestamps or a controlled replay sequence. Ordering by build or job
identifiers alone may be reported only as a declared surrogate and sensitivity
condition.

### Track C: industrial external validation

Use accepted ABB data to evaluate only the components supported by its
authoritative fields.

Experiments that omit coverage or change impact must be labelled as
restricted ablations. Their results must not be reported as evaluation of the
complete primary method.

## Full-method eligibility rule

A dataset is eligible for the complete primary method only if it provides, or
allows leakage-safe derivation of:

1. stable test identifiers;
2. pre-target historical executions and failures;
3. pre-target duration history;
4. historical binary coverage;
5. changed entities or change-impact values;
6. separate target outcomes;
7. chronological revision boundaries;
8. sufficient failure-bearing evaluation units.

If coverage or change information is absent, the dataset may only be used for
a declared restricted method or ablation.

## Artifact-inspection procedure

Before downloading a complete dataset:

1. record its canonical source and DOI;
2. record the published version;
3. record archive filenames and sizes;
4. record published checksums;
5. inspect the license;
6. inspect the README and schema;
7. identify whether sample or preview files are available.

After acquisition:

1. compute a local SHA-256 checksum;
2. preserve the downloaded artifact under `data/external/`;
3. never edit the external artifact in place;
4. create a manifest containing provenance and tool versions;
5. extract a minimal sample into `data/interim/`;
6. measure missingness and invalid records;
7. verify chronological ordering;
8. verify identifier stability;
9. verify duration units;
10. count failure-bearing cycles;
11. verify that target outcomes can be isolated;
12. record every exclusion with a machine-readable reason.

## Pilot acceptance outputs

Each pilot must produce:

- dataset and project identifiers;
- build or revision count;
- distinct test count;
- execution-record count;
- failing-record count;
- failure-bearing target count;
- duration availability and unit;
- missing-value counts;
- identifier-collision counts;
- coverage availability and granularity;
- change-information availability;
- exclusion counts and reasons;
- artifact and processed-data checksums.

## Download and storage policy

Large datasets, subject repositories, coverage matrices, and generated
artifacts remain outside Git.

Git stores only:

- manifests;
- schemas;
- acquisition scripts;
- transformation scripts;
- validation code;
- deterministic test fixtures;
- checksums;
- configuration files;
- aggregated audit summaries permitted by the source license.

## Current decision

Artifact-level inspection of RTPTorrent is complete for the LittleProxy pilot.
No single candidate currently supports every component of the complete method.

The evaluation therefore uses complementary tracks:

- Defects4J remains the controlled real-fault and coverage candidate;
- RTPTorrent is accepted as the longitudinal real-world open-source CI
  candidate;
- ABB/NEUTRON remains the industrial-history external-validation candidate.

RTPTorrent must not be described as industrial. Its failures must not be
described as independently identified faults.

The next feasibility gate is a controlled LittleProxy replay that produces
real per-test binary coverage with JaCoCo. If the replay succeeds, enriched
RTPTorrent may support the complete clustering and outlier-retention pipeline.
If it fails, RTPTorrent remains a history/change/budget track and the complete
coverage-aware method is evaluated on Defects4J or another reproducible
coverage-bearing subject.
