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

RTPTorrent 1.1 is the leading candidate for longitudinal evaluation.

Published evidence includes:

- 20 open-source Java projects;
- more than 100,000 real-world Travis CI build logs;
- source repositories and version-control metadata;
- test results;
- approximately nine years of development history;
- published baseline results.

The artifact is approximately 5 GB. Full download is deferred until its
README, archive structure, license, and sample schema have been inspected.

The following requirements remain unverified:

- test-method versus test-class granularity;
- stable test identifiers across builds;
- test-level duration availability;
- historical binary coverage availability;
- direct mapping between changed entities and tests;
- explicit fault identifiers rather than failure observations.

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
| Controlled real faults | `Pass` | `Unknown` | `Gap` |
| Longitudinal CI sequence | `Gap` | `Pass` | `Pass` |
| Industrial provenance | `Not applicable` | `Not applicable` | `Pass` for ABB datasets |
| Test-level verdicts | `Pass` | `Unknown` | `Pass` |
| Historical failure sequence | `Conditional` | `Unknown` | `Pass` |
| Test-level durations | `Conditional` | `Unknown` | `Pass` |
| Binary coverage profiles | `Conditional` | `Unknown` | `Gap` |
| Changed-entity information | `Pass` for fault-fix revisions | `Conditional` | `Gap` |
| Stable test identifiers | `Pass` | `Unknown` | `Pass` |
| Explicit fault mapping | `Pass` | `Unknown` | `Gap`; proxy only |
| Flaky-test information | `Rejected` for flaky analysis | `Unknown` | `Unknown` |
| Artifact license verified | `Conditional` | `Unknown` | `Unknown` |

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

Use an accepted longitudinal dataset to evaluate:

- historical failure rate;
- failure recency;
- duration estimation;
- chronological validation;
- time-budget behavior;
- failure detection over repeated target builds;
- temporal stability;
- decision overhead.

RTPTorrent remains a candidate until artifact inspection confirms the
required test-level fields.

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

No candidate has yet passed all mandatory gates for the complete method.

The next decision point occurs after artifact-level inspection of RTPTorrent
and NEUTRON, followed by a minimal Defects4J extraction pilot.

Until then:

- Defects4J remains the controlled real-fault candidate;
- RTPTorrent remains the longitudinal open-source CI candidate;
- ABB/NEUTRON remains the industrial-history candidate;
- the final longitudinal dataset remains an open protocol decision.