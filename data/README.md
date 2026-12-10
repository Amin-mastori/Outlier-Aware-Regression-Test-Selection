# Data Directory

This directory separates data by processing stage.

* `external/`: immutable third-party datasets and replication packages;
* `raw/`: immutable outputs collected directly from subject systems;
* `interim/`: partially cleaned or transformed data;
* `processed/`: analysis-ready datasets.

Large files are excluded from Git. Every dataset must have a manifest containing its source, version, acquisition date, checksum, schema, preprocessing command, and applicable license.

Raw and external data must never be edited in place. Transformations must write to `interim/` or `processed/`.

Small deterministic fixtures used by automated tests belong under `tests/fixtures/`.

See the [LittleProxy chronology audit](../docs/protocol/littleproxy-chronology.md) for the job-to-build join and the contract for external CI timestamps.
