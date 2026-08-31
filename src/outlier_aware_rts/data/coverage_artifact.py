"""Validated loading of materialized line-coverage artifacts."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import cast

import numpy as np
from scipy.sparse import csr_matrix, load_npz

from outlier_aware_rts.data.coverage import CoverageMatrix

COVERAGE_ARTIFACT_SCHEMA_VERSION = 1
COVERAGE_ARTIFACT_TYPE = "jacoco-line-coverage-matrix"

_CHECKSUM_FILENAME = "SHA256SUMS"
_MATRIX_FILENAME = "matrix.npz"
_METADATA_FILENAME = "metadata.json"
_TEST_IDS_FILENAME = "test-ids.json"
_ENTITY_IDS_FILENAME = "entity-ids.json"

_EXPECTED_FILENAMES = frozenset(
    {
        _CHECKSUM_FILENAME,
        _MATRIX_FILENAME,
        _METADATA_FILENAME,
        _TEST_IDS_FILENAME,
        _ENTITY_IDS_FILENAME,
    }
)
_CHECKSUM_TARGETS = _EXPECTED_FILENAMES - {
    _CHECKSUM_FILENAME,
}
_SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")

_TOP_LEVEL_KEYS = frozenset(
    {
        "schema_version",
        "status",
        "artifact_type",
        "source",
        "eligibility_contract",
        "manifest_case_count",
        "included_case_count",
        "excluded_case_count",
        "rows",
        "exclusions",
        "matrix",
    }
)
_SOURCE_KEYS = frozenset(
    {
        "manifest_path",
        "replay_directory",
        "replay_result_schema_version",
        "subject_commit",
        "job_id",
        "replay_image",
        "maven_cache_volume",
        "jacoco_version",
        "java_tool_options",
    }
)
_ELIGIBILITY_KEYS = frozenset(
    {
        "outcome_matches_manifest",
        "minimum_covered_entities",
    }
)
_MATRIX_KEYS = frozenset(
    {
        "file",
        "test_ids_file",
        "entity_ids_file",
        "format",
        "dtype",
        "n_tests",
        "n_entities",
        "nnz",
        "density",
    }
)
_ROW_KEYS = frozenset(
    {
        "row_index",
        "manifest_index",
        "test_id",
        "output_key",
        "covered_entities",
        "recorded_failed",
        "evidence_manifest_sha256",
    }
)
_EXCLUSION_KEYS = frozenset(
    {
        "manifest_index",
        "test_id",
        "output_key",
        "covered_entities",
        "recorded_failed",
        "evidence_manifest_sha256",
        "reason",
    }
)
_EXCLUSION_REASONS = frozenset(
    {
        "outcome-mismatch",
        "zero-coverage",
    }
)


def _freeze_json(value: object) -> object:
    """Recursively copy and freeze one JSON-compatible value."""

    if isinstance(value, Mapping):
        frozen: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(
                    "metadata object keys must be strings",
                )
            frozen[key] = _freeze_json(item)
        return MappingProxyType(frozen)

    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json(item) for item in value)

    if value is None or isinstance(
        value,
        (str, int, float, bool),
    ):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(
                "metadata numbers must be finite",
            )
        return value

    raise TypeError(
        "metadata must contain only JSON-compatible values",
    )


@dataclass(frozen=True, slots=True, init=False, eq=False)
class CoverageArtifact:
    """Immutable validated coverage artifact and provenance metadata."""

    directory: Path
    coverage: CoverageMatrix
    metadata: Mapping[str, object] = field(repr=False)

    def __init__(
        self,
        *,
        directory: Path,
        coverage: CoverageMatrix,
        metadata: Mapping[str, object],
    ) -> None:
        """Copy and freeze one validated artifact contract."""

        if not isinstance(directory, Path):
            raise TypeError(
                "directory must be a pathlib.Path",
            )
        if not isinstance(coverage, CoverageMatrix):
            raise TypeError(
                "coverage must be a CoverageMatrix",
            )
        if not isinstance(metadata, Mapping):
            raise TypeError(
                "metadata must be a mapping",
            )

        frozen_metadata = cast(
            Mapping[str, object],
            _freeze_json(metadata),
        )

        object.__setattr__(
            self,
            "directory",
            directory.resolve(),
        )
        object.__setattr__(
            self,
            "coverage",
            coverage,
        )
        object.__setattr__(
            self,
            "metadata",
            frozen_metadata,
        )


def _require_mapping(
    value: object,
    *,
    field_name: str,
) -> dict[str, object]:
    """Require one JSON object."""

    if not isinstance(value, dict):
        raise TypeError(
            f"{field_name} must be a JSON object",
        )
    return cast(dict[str, object], value)


def _require_list(
    value: object,
    *,
    field_name: str,
) -> list[object]:
    """Require one JSON array."""

    if not isinstance(value, list):
        raise TypeError(
            f"{field_name} must be a JSON array",
        )
    return cast(list[object], value)


def _require_exact_keys(
    value: Mapping[str, object],
    expected: frozenset[str],
    *,
    field_name: str,
) -> None:
    """Require an exact schema field set."""

    if set(value) != expected:
        raise ValueError(
            f"{field_name} fields do not match schema",
        )


def _require_text(
    value: object,
    *,
    field_name: str,
) -> str:
    """Require normalized non-empty text."""

    if not isinstance(value, str):
        raise TypeError(
            f"{field_name} must be a string",
        )

    normalized = value.strip()
    if not normalized:
        raise ValueError(
            f"{field_name} must not be empty",
        )
    if normalized != value:
        raise ValueError(
            f"{field_name} must be normalized",
        )
    return value


def _require_integer(
    value: object,
    *,
    field_name: str,
) -> int:
    """Require one non-negative JSON integer."""

    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise TypeError(
            f"{field_name} must be a non-negative integer",
        )
    return value


def _require_boolean(
    value: object,
    *,
    field_name: str,
) -> bool:
    """Require one JSON Boolean."""

    if not isinstance(value, bool):
        raise TypeError(
            f"{field_name} must be a boolean",
        )
    return value


def _require_number(
    value: object,
    *,
    field_name: str,
) -> float:
    """Require one finite JSON number."""

    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise TypeError(
            f"{field_name} must be a number",
        )

    normalized = float(value)
    if not math.isfinite(normalized):
        raise ValueError(
            f"{field_name} must be finite",
        )
    return normalized


def _require_sha256(
    value: object,
    *,
    field_name: str,
) -> str:
    """Require one lowercase SHA-256 digest."""

    digest = _require_text(
        value,
        field_name=field_name,
    )
    if _SHA256_PATTERN.fullmatch(digest) is None:
        raise ValueError(
            f"{field_name} must be a lowercase SHA-256 digest",
        )
    return digest


def _load_json(
    path: Path,
) -> object:
    """Load one UTF-8 JSON value."""

    try:
        loaded: object = json.loads(
            path.read_text(encoding="utf-8"),
        )
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(
            f"invalid JSON file: {path.name}",
        ) from error
    return loaded


def _sha256(
    path: Path,
) -> str:
    """Calculate a file SHA-256 digest in bounded chunks."""

    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_file_set(
    directory: Path,
) -> None:
    """Require the exact top-level artifact file set."""

    entries = tuple(directory.iterdir())
    observed_names = {entry.name for entry in entries}

    if observed_names != _EXPECTED_FILENAMES or any(
        not entry.is_file() or entry.is_symlink() for entry in entries
    ):
        raise ValueError(
            "coverage artifact file set does not match schema",
        )


def _validate_checksums(
    directory: Path,
) -> None:
    """Verify exact checksum targets and all recorded digests."""

    checksum_path = directory / _CHECKSUM_FILENAME
    lines = checksum_path.read_text(
        encoding="utf-8",
    ).splitlines()

    recorded: dict[str, str] = {}

    for line in lines:
        parts = line.split("  ", maxsplit=1)
        if len(parts) != 2:
            raise ValueError(
                "invalid coverage artifact checksum line",
            )

        digest, relative_name = parts
        relative_path = Path(relative_name)

        if (
            _SHA256_PATTERN.fullmatch(digest) is None
            or relative_path.parts != (relative_name,)
            or relative_name in recorded
        ):
            raise ValueError(
                "invalid coverage artifact checksum entry",
            )

        recorded[relative_name] = digest

    if set(recorded) != _CHECKSUM_TARGETS:
        raise ValueError(
            "coverage artifact checksum targets do not match schema",
        )

    for relative_name, expected_digest in recorded.items():
        observed_digest = _sha256(
            directory / relative_name,
        )
        if observed_digest != expected_digest:
            raise ValueError(
                f"coverage artifact checksum mismatch: {relative_name}",
            )


def _validate_source(
    value: object,
) -> None:
    """Validate artifact source provenance."""

    source = _require_mapping(
        value,
        field_name="metadata.source",
    )
    _require_exact_keys(
        source,
        _SOURCE_KEYS,
        field_name="metadata.source",
    )

    for field_name in (
        "manifest_path",
        "replay_directory",
        "subject_commit",
        "job_id",
        "replay_image",
        "maven_cache_volume",
        "jacoco_version",
        "java_tool_options",
    ):
        _require_text(
            source[field_name],
            field_name=f"metadata.source.{field_name}",
        )

    replay_schema = _require_integer(
        source["replay_result_schema_version"],
        field_name=("metadata.source.replay_result_schema_version"),
    )
    if replay_schema < 1:
        raise ValueError(
            "replay result schema version must be positive",
        )


def _validate_eligibility_contract(
    value: object,
) -> None:
    """Validate the schema-v1 row eligibility contract."""

    contract = _require_mapping(
        value,
        field_name="metadata.eligibility_contract",
    )
    _require_exact_keys(
        contract,
        _ELIGIBILITY_KEYS,
        field_name="metadata.eligibility_contract",
    )

    outcome_required = _require_boolean(
        contract["outcome_matches_manifest"],
        field_name=("metadata.eligibility_contract.outcome_matches_manifest"),
    )
    minimum_coverage = _require_integer(
        contract["minimum_covered_entities"],
        field_name=("metadata.eligibility_contract.minimum_covered_entities"),
    )

    if not outcome_required:
        raise ValueError(
            "eligible rows must require manifest outcome agreement",
        )
    if minimum_coverage != 1:
        raise ValueError(
            "schema-v1 minimum covered entities must equal one",
        )


def _validate_matrix_metadata(
    value: object,
    coverage: CoverageMatrix,
) -> None:
    """Match serialized matrix metadata to loaded coverage."""

    matrix_metadata = _require_mapping(
        value,
        field_name="metadata.matrix",
    )
    _require_exact_keys(
        matrix_metadata,
        _MATRIX_KEYS,
        field_name="metadata.matrix",
    )

    expected_text = {
        "file": _MATRIX_FILENAME,
        "test_ids_file": _TEST_IDS_FILENAME,
        "entity_ids_file": _ENTITY_IDS_FILENAME,
        "format": "csr",
        "dtype": "bool",
    }
    for field_name, expected in expected_text.items():
        observed = _require_text(
            matrix_metadata[field_name],
            field_name=f"metadata.matrix.{field_name}",
        )
        if observed != expected:
            raise ValueError(
                f"metadata.matrix.{field_name} does not match artifact",
            )

    expected_integers = {
        "n_tests": coverage.n_tests,
        "n_entities": coverage.n_entities,
        "nnz": int(coverage.matrix.nnz),
    }
    for (
        integer_field_name,
        expected_integer,
    ) in expected_integers.items():
        observed_integer = _require_integer(
            matrix_metadata[integer_field_name],
            field_name=f"metadata.matrix.{integer_field_name}",
        )
        if observed_integer != expected_integer:
            raise ValueError(
                f"metadata.matrix.{integer_field_name} does not match artifact",
            )

    observed_density = _require_number(
        matrix_metadata["density"],
        field_name="metadata.matrix.density",
    )
    expected_density = coverage.matrix.nnz / (coverage.n_tests * coverage.n_entities)
    if not math.isclose(
        observed_density,
        expected_density,
        rel_tol=0.0,
        abs_tol=1e-15,
    ):
        raise ValueError(
            "metadata.matrix.density does not match artifact",
        )


def _validate_case_metadata(
    metadata: Mapping[str, object],
    coverage: CoverageMatrix,
) -> None:
    """Validate included rows and preserved exclusions."""

    manifest_count = _require_integer(
        metadata["manifest_case_count"],
        field_name="metadata.manifest_case_count",
    )
    included_count = _require_integer(
        metadata["included_case_count"],
        field_name="metadata.included_case_count",
    )
    excluded_count = _require_integer(
        metadata["excluded_case_count"],
        field_name="metadata.excluded_case_count",
    )
    rows = _require_list(
        metadata["rows"],
        field_name="metadata.rows",
    )
    exclusions = _require_list(
        metadata["exclusions"],
        field_name="metadata.exclusions",
    )

    if included_count != len(rows) or included_count != coverage.n_tests:
        raise ValueError(
            "included case count does not match coverage rows",
        )
    if excluded_count != len(exclusions):
        raise ValueError(
            "excluded case count does not match exclusions",
        )
    if manifest_count != included_count + excluded_count:
        raise ValueError(
            "manifest case count does not match included and excluded cases",
        )

    row_counts = [
        int(value)
        for value in coverage.matrix.getnnz(
            axis=1,
        )
    ]
    manifest_indices: list[int] = []
    row_manifest_indices: list[int] = []
    exclusion_manifest_indices: list[int] = []
    test_ids: set[str] = set()
    output_keys: set[str] = set()

    for position, raw_row in enumerate(rows):
        row = _require_mapping(
            raw_row,
            field_name=f"metadata.rows[{position}]",
        )
        _require_exact_keys(
            row,
            _ROW_KEYS,
            field_name=f"metadata.rows[{position}]",
        )

        row_index = _require_integer(
            row["row_index"],
            field_name=(f"metadata.rows[{position}].row_index"),
        )
        manifest_index = _require_integer(
            row["manifest_index"],
            field_name=(f"metadata.rows[{position}].manifest_index"),
        )
        test_id = _require_text(
            row["test_id"],
            field_name=(f"metadata.rows[{position}].test_id"),
        )
        output_key = _require_text(
            row["output_key"],
            field_name=(f"metadata.rows[{position}].output_key"),
        )
        covered_entities = _require_integer(
            row["covered_entities"],
            field_name=(f"metadata.rows[{position}].covered_entities"),
        )
        _require_boolean(
            row["recorded_failed"],
            field_name=(f"metadata.rows[{position}].recorded_failed"),
        )
        _require_sha256(
            row["evidence_manifest_sha256"],
            field_name=(f"metadata.rows[{position}].evidence_manifest_sha256"),
        )

        if row_index != position:
            raise ValueError(
                "metadata row indices must be contiguous from zero",
            )
        if test_id != coverage.test_ids[position]:
            raise ValueError(
                "metadata row test identifiers do not match coverage order",
            )
        if covered_entities != row_counts[position] or covered_entities < 1:
            raise ValueError(
                "metadata row coverage count does not match matrix",
            )
        if output_key in output_keys:
            raise ValueError(
                "artifact output keys must be unique",
            )

        test_ids.add(test_id)
        output_keys.add(output_key)
        manifest_indices.append(manifest_index)
        row_manifest_indices.append(manifest_index)

    for position, raw_exclusion in enumerate(
        exclusions,
    ):
        exclusion = _require_mapping(
            raw_exclusion,
            field_name=(f"metadata.exclusions[{position}]"),
        )
        _require_exact_keys(
            exclusion,
            _EXCLUSION_KEYS,
            field_name=(f"metadata.exclusions[{position}]"),
        )

        manifest_index = _require_integer(
            exclusion["manifest_index"],
            field_name=(f"metadata.exclusions[{position}].manifest_index"),
        )
        test_id = _require_text(
            exclusion["test_id"],
            field_name=(f"metadata.exclusions[{position}].test_id"),
        )
        output_key = _require_text(
            exclusion["output_key"],
            field_name=(f"metadata.exclusions[{position}].output_key"),
        )
        covered_entities = _require_integer(
            exclusion["covered_entities"],
            field_name=(f"metadata.exclusions[{position}].covered_entities"),
        )
        _require_boolean(
            exclusion["recorded_failed"],
            field_name=(f"metadata.exclusions[{position}].recorded_failed"),
        )
        _require_sha256(
            exclusion["evidence_manifest_sha256"],
            field_name=(f"metadata.exclusions[{position}].evidence_manifest_sha256"),
        )
        reason = _require_text(
            exclusion["reason"],
            field_name=(f"metadata.exclusions[{position}].reason"),
        )

        if reason not in _EXCLUSION_REASONS:
            raise ValueError(
                "unsupported coverage exclusion reason",
            )
        if reason == "zero-coverage" and covered_entities != 0:
            raise ValueError(
                "zero-coverage exclusion must record zero covered entities",
            )
        if test_id in test_ids:
            raise ValueError(
                "artifact test identifiers must be unique",
            )
        if output_key in output_keys:
            raise ValueError(
                "artifact output keys must be unique",
            )

        test_ids.add(test_id)
        output_keys.add(output_key)
        manifest_indices.append(manifest_index)
        exclusion_manifest_indices.append(
            manifest_index,
        )

    if row_manifest_indices != sorted(
        row_manifest_indices,
    ):
        raise ValueError(
            "included manifest indices must be increasing",
        )
    if exclusion_manifest_indices != sorted(
        exclusion_manifest_indices,
    ):
        raise ValueError(
            "excluded manifest indices must be increasing",
        )
    if sorted(manifest_indices) != list(
        range(manifest_count),
    ):
        raise ValueError(
            "manifest indices must be complete and unique",
        )


def _validate_metadata(
    metadata: dict[str, object],
    coverage: CoverageMatrix,
) -> None:
    """Validate schema-v1 metadata against loaded coverage."""

    _require_exact_keys(
        metadata,
        _TOP_LEVEL_KEYS,
        field_name="metadata",
    )

    schema_version = _require_integer(
        metadata["schema_version"],
        field_name="metadata.schema_version",
    )
    if schema_version != COVERAGE_ARTIFACT_SCHEMA_VERSION:
        raise ValueError(
            "unsupported coverage artifact schema version",
        )

    status = _require_text(
        metadata["status"],
        field_name="metadata.status",
    )
    if status != "complete":
        raise ValueError(
            "coverage artifact status must be complete",
        )

    artifact_type = _require_text(
        metadata["artifact_type"],
        field_name="metadata.artifact_type",
    )
    if artifact_type != COVERAGE_ARTIFACT_TYPE:
        raise ValueError(
            "unsupported coverage artifact type",
        )

    _validate_source(metadata["source"])
    _validate_eligibility_contract(
        metadata["eligibility_contract"],
    )
    _validate_matrix_metadata(
        metadata["matrix"],
        coverage,
    )
    _validate_case_metadata(
        metadata,
        coverage,
    )


def load_coverage_artifact(
    directory: Path,
) -> CoverageArtifact:
    """Load a complete checksummed line-coverage artifact."""

    if not isinstance(directory, Path):
        raise TypeError(
            "directory must be a pathlib.Path",
        )
    if directory.is_symlink():
        raise ValueError(
            "coverage artifact directory must not be a symbolic link",
        )
    if not directory.is_dir():
        raise FileNotFoundError(
            f"coverage artifact directory does not exist: {directory}",
        )

    resolved_directory = directory.resolve()
    _validate_file_set(resolved_directory)
    _validate_checksums(resolved_directory)

    test_ids_value = _load_json(
        resolved_directory / _TEST_IDS_FILENAME,
    )
    entity_ids_value = _load_json(
        resolved_directory / _ENTITY_IDS_FILENAME,
    )
    test_ids = _require_list(
        test_ids_value,
        field_name=_TEST_IDS_FILENAME,
    )
    entity_ids = _require_list(
        entity_ids_value,
        field_name=_ENTITY_IDS_FILENAME,
    )

    try:
        loaded_sparse = load_npz(
            resolved_directory / _MATRIX_FILENAME,
        )
    except Exception as error:
        raise ValueError(
            "invalid sparse coverage matrix",
        ) from error

    if loaded_sparse.format != "csr":
        raise ValueError(
            "serialized coverage matrix must use CSR format",
        )
    if loaded_sparse.dtype != np.dtype(np.bool_):
        raise ValueError(
            "serialized coverage matrix must use Boolean dtype",
        )

    loaded_matrix = csr_matrix(
        loaded_sparse,
        copy=True,
    )
    loaded_matrix.check_format(full_check=True)

    if (
        not loaded_matrix.has_canonical_format
        or not np.equal(
            loaded_matrix.data,
            True,
        ).all()
    ):
        raise ValueError(
            "serialized coverage matrix must be canonical without explicit zeros",
        )

    coverage = CoverageMatrix(
        test_ids=cast(list[str], test_ids),
        entity_ids=cast(list[str], entity_ids),
        matrix=loaded_matrix,
    )

    if test_ids != list(coverage.test_ids):
        raise ValueError(
            "serialized test identifiers must be normalized",
        )
    if entity_ids != list(coverage.entity_ids):
        raise ValueError(
            "serialized entity identifiers must be normalized",
        )

    metadata_value = _load_json(
        resolved_directory / _METADATA_FILENAME,
    )
    metadata = _require_mapping(
        metadata_value,
        field_name=_METADATA_FILENAME,
    )
    _validate_metadata(
        metadata,
        coverage,
    )

    return CoverageArtifact(
        directory=resolved_directory,
        coverage=coverage,
        metadata=metadata,
    )
