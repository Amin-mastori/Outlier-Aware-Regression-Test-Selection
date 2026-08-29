<div align="center">

# Regression Test Data Contract

**A leakage-safe and reproducible data specification for outlier-aware regression test selection**

`Status: Draft` · `Schema: 1.0.0` · `Updated: 2026-08-28`

</div>

---

## Overview

This document defines the data boundary for the outlier-aware regression
test selection pipeline. It specifies which information is available before
selection, which values represent execution cost, and which observations are
reserved exclusively for evaluation.

The contract has three primary goals:

- prevent information leakage from the target revision;
- preserve the provenance of every feature;
- support reproducible experiments across projects and revisions.

> [!IMPORTANT]
> Current-revision outcomes must never be used to construct features for
> selecting tests in that same revision.

## Contents

- [Data lifecycle](#data-lifecycle)
- [Design principles](#design-principles)
- [Build context](#build-context)
- [Selection-time inputs](#selection-time-inputs)
- [Coverage representation](#coverage-representation)
- [Evaluation-only outcomes](#evaluation-only-outcomes)
- [Derived features](#derived-features)
- [Distance contract](#distance-contract)
- [Leakage prevention](#leakage-prevention)
- [Processed-data layout](#processed-data-layout)
- [Validation rules](#validation-rules)
- [Implementation mapping](#implementation-mapping)
- [Open experimental decisions](#open-experimental-decisions)
- [Schema versioning](#schema-versioning)

---

## Data lifecycle

```mermaid
flowchart TD
    H["Historical executions"] --> F["Pre-execution features"]
    C["Historical coverage"] --> F
    F --> S["Selection under time budget"]
    S --> E["Target-revision execution"]
    E --> O["Evaluation-only outcomes"]
```

The leakage boundary is located between historical inputs and
target-revision execution. Everything above that boundary may be used for
selection; everything observed after execution is evaluation-only data.

---

## Design principles

| Principle | Decision | Rationale |
|---|---|---|
| Temporal validity | Features must exist before target-suite execution | Prevents future-information leakage |
| Outcome isolation | Current outcomes are stored separately | Protects experimental validity |
| Cost separation | Estimated duration is a budget cost | Avoids double-counting execution cost |
| Provenance | Every feature records its source revision | Enables auditing and reproduction |
| Raw-data preservation | Authoritative raw observations are retained | Allows alternative feature derivations |
| Determinism | Seeds and configurations are recorded | Supports repeatable runs |
| Stable identity | Test identifiers are unique per revision | Prevents incorrect joins and row alignment |

---

## Build context

Each experimental unit represents one target revision.

| Field | Type | Constraint | Purpose |
|---|---|---|---|
| `schema_version` | `str` | Must equal `1.0.0` | Schema compatibility |
| `dataset_id` | `str` | Non-empty | Dataset provenance |
| `project_id` | `str` | Non-empty | Subject identifier |
| `target_revision` | `str` | Non-empty | Revision under evaluation |
| `feature_cutoff_revision` | `str` | Earlier than target | Leakage boundary |
| `coverage_source_revision` | `str` | Not later than cutoff | Coverage provenance |
| `history_window_size` | `int` | Greater than zero | Historical observation window |
| `random_seed` | `int` | Non-negative | Reproducibility |

> [!NOTE]
> Revision ordering is dataset-specific. The data adapter is responsible for
> verifying that the feature cutoff and coverage source do not occur after
> the target revision.

---

## Selection-time inputs

The following fields may be used before executing the target test suite.

| Field | Type | Constraint | Primary role |
|---|---|---|---|
| `test_id` | `str` | Non-empty and unique | Stable identity |
| `historical_executions` | `int` | Greater than or equal to zero | History support |
| `historical_failures` | `int` | Between zero and executions | Failure history |
| `builds_since_last_failure` | `int \| None` | Non-negative when present | Failure recency |
| `change_impact_score` | `float` | In `[0, 1]` | Change relevance |
| `estimated_duration_seconds` | `float` | Greater than zero | Budget cost |

### History invariants

The following relationships must hold:

- `historical_failures <= historical_executions`;
- `builds_since_last_failure` is `None` when no historical failure exists;
- `builds_since_last_failure` is non-null when at least one historical
  failure exists;
- all historical observations occur at or before the feature cutoff.

### Duration estimation

`estimated_duration_seconds` must be derived only from executions preceding
the target revision.

The initial estimator is the median historical duration because it is less
sensitive to transient runtime spikes than a single observation.

> [!IMPORTANT]
> Estimated duration is a hard-budget cost in the primary method. It is not
> part of the primary risk score.

---

## Coverage representation

Coverage is stored independently from scalar metadata.

| Dimension | Meaning |
|---|---|
| Rows | Test cases ordered by `test_id` |
| Columns | Stable covered-entity identifiers |
| Values | Binary coverage indicators |
| In-memory format | SciPy CSR sparse matrix |
| Persistent format | Compressed sparse matrix plus entity mapping |

### Coverage requirements

- coverage values must be binary;
- duplicate covered-entity identifiers are invalid;
- the matrix row count must match the feature-table row count;
- row ordering must exactly match the ordered `test_id` sequence;
- empty coverage rows are permitted and handled explicitly;
- coverage provenance must identify its source revision.

The primary coverage source must not require executing the complete target
test suite before selection. Historical or previously collected coverage
profiles are therefore used as selection inputs.

> [!WARNING]
> Coverage collected by executing the complete target suite may be useful as
> an offline oracle, but it must be labelled explicitly and must not be
> presented as deployable selection-time information.

---

## Evaluation-only outcomes

These values become available only after target-revision execution.

| Field | Type | Constraint | Evaluation purpose |
|---|---|---|---|
| `test_id` | `str` | Must match an input test | Join key |
| `observed_duration_seconds` | `float` | Greater than zero | Actual cost |
| `failed` | `bool` | Required | Failure observation |
| `detected_fault_ids` | `tuple[str, ...]` | Unique identifiers | Fault-effectiveness metrics |

Evaluation-only outcomes support:

- NAPFD;
- APFDc;
- fault recall;
- time to first fault;
- budget utilization;
- decision overhead;
- outlier contribution analysis.

> [!CAUTION]
> No field from the target-revision outcome table may enter feature
> construction, normalization, clustering, prioritization, or
> hyperparameter tuning for that same evaluation unit.

---

## Derived features

Derived features are computed during an experimental run. They are not
stored as authoritative raw observations.

| Derived value | Raw source | Configuration required |
|---|---|---|
| Smoothed failure rate | Execution and failure counts | Smoothing function and constants |
| Failure-recency score | Builds since last failure | Decay function and parameters |
| Change-impact value | Change and coverage information | Aggregation and scaling rule |
| Metadata vector | Historical and change features | Feature list and scaling method |
| Estimated execution cost | Historical durations | Estimator and history window |

Every run must record:

- smoothing constants;
- recency-decay parameters;
- normalization parameters;
- selected metadata fields;
- feature weights;
- random seed;
- implementation version.

---

## Distance contract

The proposed combined distance is:

$$
D(i,j)
=
\alpha D_{\text{Jaccard}}(i,j)
+
(1-\alpha)D_{\text{metadata}}(i,j),
\qquad 0 \leq \alpha \leq 1.
$$

| Symbol | Meaning |
|---|---|
| $D_{\text{Jaccard}}$ | Distance between binary coverage profiles |
| $D_{\text{metadata}}$ | Distance between normalized metadata vectors |
| $\alpha$ | Coverage-versus-metadata mixing coefficient |

### Primary representation

The primary metadata distance uses:

- historical failure information;
- failure recency;
- change impact.

Estimated duration is excluded because it is already enforced through the
hard time budget.

### Ablation representation

A separate ablation variant may add estimated duration to the metadata
vector. This makes the effect of cost-aware clustering measurable without
silently using execution cost twice.

### Required distance properties

The implementation and tests must verify:

- symmetry;
- a zero diagonal;
- finite values;
- output values in `[0, 1]`;
- correct behavior at `alpha = 0`;
- correct behavior at `alpha = 1`;
- explicit handling of two empty coverage profiles.

---

## Leakage prevention

For every target revision:

- feature revisions must not exceed the feature cutoff;
- coverage provenance must not exceed the permitted cutoff;
- current outcomes must remain in a separate table;
- normalization must not use current outcome labels;
- hyperparameter tuning and final evaluation subjects must be separated;
- offline-oracle information must be explicitly labelled;
- feature generation parameters must be retained with the run manifest.

A valid experimental sequence is:

```text
historical data
    → feature construction
    → normalization
    → distance computation
    → clustering
    → budgeted selection
    → target execution
    → evaluation
```

---

## Processed-data layout

```text
data/processed/<dataset>/<project>/<target-revision>/
├── context.json
├── test_features.parquet
├── coverage_matrix.npz
├── coverage_entities.parquet
└── outcomes.parquet
```

| Artifact | Contents |
|---|---|
| `context.json` | Revision boundaries, schema version, seed, and provenance |
| `test_features.parquet` | Selection-time scalar inputs |
| `coverage_matrix.npz` | Binary sparse coverage matrix |
| `coverage_entities.parquet` | Stable coverage-column mapping |
| `outcomes.parquet` | Evaluation-only observations |

Large generated artifacts remain outside Git. Their checksums, generation
configuration, and tool versions must be retained for reproducibility.

---

## Validation rules

The implementation must reject the following conditions.

### Identity and alignment

- empty test identifiers;
- duplicate test identifiers;
- inconsistent feature and coverage row counts;
- inconsistent test ordering across artifacts;
- duplicate coverage-entity identifiers.

### Historical features

- negative execution or failure counts;
- failure counts greater than execution counts;
- invalid failure-recency combinations;
- history observations after the feature cutoff.

### Cost and change information

- non-positive duration estimates;
- non-finite numeric values;
- change-impact values outside `[0, 1]`.

### Coverage

- non-binary values;
- negative values;
- incompatible matrix dimensions;
- missing provenance.

### Experimental validity

- target outcomes supplied as selection features;
- coverage collected after the permitted cutoff without an oracle label;
- unsupported schema versions;
- missing run configuration or random seed.

---

## Implementation mapping

| Responsibility | Package |
|---|---|
| Schema and validation models | `outlier_aware_rts.data` |
| Feature derivation and scaling | `outlier_aware_rts.features` |
| Jaccard and metadata distances | `outlier_aware_rts.distance` |
| DBSCAN and medoid extraction | `outlier_aware_rts.clustering` |
| Time-budgeted selection | `outlier_aware_rts.selection` |
| Metrics and statistical summaries | `outlier_aware_rts.evaluation` |

---

## Open experimental decisions

| Decision | Status | Resolution method |
|---|---|---|
| Failure-rate smoothing | Open | Pilot experiment |
| Failure-recency decay | Open | Sensitivity analysis |
| Robust metadata scaling | Open | Pilot and ablation |
| Metadata distance metric | Primary normalized RMS implemented | Alternative-metric ablation |
| Duration in clustering representation | Ablation only | Primary-versus-ablation comparison |
| History-window size | Open | Sensitivity analysis |
| Coverage entity granularity | Open | Dataset feasibility and ablation |

These decisions must be resolved through evidence rather than fixed solely
for convenience.

---

## Schema versioning

The contract follows semantic versioning:

- **major:** incompatible field or meaning changes;
- **minor:** backward-compatible additions;
- **patch:** documentation or clarification changes.

Experimental outputs must store the exact schema version used to generate
them.

---

## Change log

| Version | Date | Summary |
|---|---|---|
| `1.0.0-draft` | 2026-08-28 | Initial leakage-safe data contract |
