"""Tests for validated materialized coverage artifact loading."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, MutableMapping
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import MappingProxyType
from typing import cast

import numpy as np
import pytest
from scipy.sparse import csc_matrix, csr_matrix, save_npz

from outlier_aware_rts.data import (
    COVERAGE_ARTIFACT_SCHEMA_VERSION,
    CoverageArtifact,
    CoverageMatrix,
    load_coverage_artifact,
)


def _write_json(
    path: Path,
    value: object,
) -> None:
    path.write_text(
        json.dumps(
            value,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _write_checksums(directory: Path) -> None:
    targets = sorted(
        path for path in directory.iterdir() if path.is_file() and path.name != "SHA256SUMS"
    )
    lines = [f"{_sha256(path)}  {path.name}" for path in targets]
    (directory / "SHA256SUMS").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


def _valid_matrix() -> csr_matrix:
    return csr_matrix(
        np.array(
            [
                [True, False, True],
                [False, True, False],
            ],
            dtype=np.bool_,
        ),
    )


def _valid_metadata() -> dict[str, object]:
    return {
        "schema_version": 1,
        "status": "complete",
        "artifact_type": "jacoco-line-coverage-matrix",
        "source": {
            "manifest_path": "data/interim/test-classes.csv",
            "replay_directory": "data/interim/runs",
            "replay_result_schema_version": 3,
            "subject_commit": "0123456789abcdef0123456789abcdef01234567",
            "job_id": "job-fixture",
            "replay_image": "fixture-image@sha256:0123456789abcdef",
            "maven_cache_volume": "fixture-cache",
            "jacoco_version": "0.8.14",
            "java_tool_options": "-Djdk.tls.client.protocols=TLSv1.2",
        },
        "eligibility_contract": {
            "outcome_matches_manifest": True,
            "minimum_covered_entities": 1,
        },
        "manifest_case_count": 4,
        "included_case_count": 2,
        "excluded_case_count": 2,
        "rows": [
            {
                "row_index": 0,
                "manifest_index": 0,
                "test_id": "org.example.AlphaTest",
                "output_key": "000-alpha",
                "covered_entities": 2,
                "recorded_failed": False,
                "evidence_manifest_sha256": "a" * 64,
            },
            {
                "row_index": 1,
                "manifest_index": 3,
                "test_id": "org.example.BetaTest",
                "output_key": "003-beta",
                "covered_entities": 1,
                "recorded_failed": False,
                "evidence_manifest_sha256": "b" * 64,
            },
        ],
        "exclusions": [
            {
                "manifest_index": 1,
                "test_id": "org.example.GammaTest",
                "output_key": "001-gamma",
                "covered_entities": 4,
                "recorded_failed": True,
                "evidence_manifest_sha256": "c" * 64,
                "reason": "outcome-mismatch",
            },
            {
                "manifest_index": 2,
                "test_id": "org.example.DeltaTest",
                "output_key": "002-delta",
                "covered_entities": 0,
                "recorded_failed": False,
                "evidence_manifest_sha256": "d" * 64,
                "reason": "zero-coverage",
            },
        ],
        "matrix": {
            "file": "matrix.npz",
            "test_ids_file": "test-ids.json",
            "entity_ids_file": "entity-ids.json",
            "format": "csr",
            "dtype": "bool",
            "n_tests": 2,
            "n_entities": 3,
            "nnz": 3,
            "density": 0.5,
        },
    }


def _create_artifact(
    root: Path,
    *,
    name: str = "artifact",
) -> Path:
    directory = root / name
    directory.mkdir()

    save_npz(
        directory / "matrix.npz",
        _valid_matrix(),
        compressed=True,
    )
    _write_json(
        directory / "test-ids.json",
        [
            "org.example.AlphaTest",
            "org.example.BetaTest",
        ],
    )
    _write_json(
        directory / "entity-ids.json",
        [
            "org/example/Subject.java:10",
            "org/example/Subject.java:20",
            "org/example/Subject.java:30",
        ],
    )
    _write_json(
        directory / "metadata.json",
        _valid_metadata(),
    )
    _write_checksums(directory)
    return directory


def _read_metadata(
    directory: Path,
) -> dict[str, object]:
    loaded: object = json.loads(
        (directory / "metadata.json").read_text(
            encoding="utf-8",
        ),
    )
    if not isinstance(loaded, dict):
        raise TypeError("fixture metadata must be an object")
    return cast(dict[str, object], loaded)


def _mapping(
    value: object,
) -> dict[str, object]:
    if not isinstance(value, dict):
        raise TypeError("fixture value must be an object")
    return cast(dict[str, object], value)


def _list(
    value: object,
) -> list[object]:
    if not isinstance(value, list):
        raise TypeError("fixture value must be an array")
    return cast(list[object], value)


def _rewrite_metadata(
    directory: Path,
    metadata: dict[str, object],
) -> None:
    _write_json(
        directory / "metadata.json",
        metadata,
    )
    _write_checksums(directory)


def _assign_directory(
    artifact: CoverageArtifact,
    directory: Path,
) -> None:
    artifact.directory = directory  # type: ignore[misc]


def test_loads_valid_artifact_and_freezes_metadata(
    tmp_path: Path,
) -> None:
    directory = _create_artifact(tmp_path)

    artifact = load_coverage_artifact(directory)

    assert isinstance(artifact, CoverageArtifact)
    assert artifact.directory == directory.resolve()
    assert artifact.coverage.test_ids == (
        "org.example.AlphaTest",
        "org.example.BetaTest",
    )
    assert artifact.coverage.entity_ids == (
        "org/example/Subject.java:10",
        "org/example/Subject.java:20",
        "org/example/Subject.java:30",
    )
    assert artifact.coverage.matrix.format == "csr"
    assert artifact.coverage.matrix.dtype == np.dtype(np.bool_)
    assert artifact.coverage.matrix.shape == (2, 3)
    assert artifact.coverage.matrix.nnz == 3
    np.testing.assert_array_equal(
        artifact.coverage.matrix.toarray(),
        _valid_matrix().toarray(),
    )

    assert isinstance(artifact.metadata, MappingProxyType)
    matrix_metadata = artifact.metadata["matrix"]
    rows = artifact.metadata["rows"]
    assert isinstance(matrix_metadata, MappingProxyType)
    assert isinstance(rows, tuple)

    mutable_metadata = cast(
        MutableMapping[str, object],
        artifact.metadata,
    )
    mutable_matrix_metadata = cast(
        MutableMapping[str, object],
        matrix_metadata,
    )

    with pytest.raises(TypeError):
        mutable_metadata["status"] = "modified"

    with pytest.raises(TypeError):
        mutable_matrix_metadata["n_tests"] = 0

    with pytest.raises(FrozenInstanceError):
        _assign_directory(
            artifact,
            tmp_path,
        )


def test_result_constructor_defensively_freezes_json_metadata(
    tmp_path: Path,
) -> None:
    coverage = CoverageMatrix(
        test_ids=("alpha",),
        entity_ids=("entity",),
        matrix=csr_matrix(
            np.array([[True]], dtype=np.bool_),
        ),
    )
    nested: dict[str, object] = {
        "items": [
            1,
            2.5,
            None,
            True,
        ],
    }
    metadata: dict[str, object] = {
        "nested": nested,
    }

    artifact = CoverageArtifact(
        directory=tmp_path / "relative" / ".." / "artifact",
        coverage=coverage,
        metadata=metadata,
    )
    nested["items"] = []

    frozen_nested = artifact.metadata["nested"]
    assert isinstance(frozen_nested, Mapping)
    assert frozen_nested["items"] == (
        1,
        2.5,
        None,
        True,
    )
    assert artifact.directory == (tmp_path / "artifact").resolve()


def test_result_constructor_rejects_invalid_argument_types(
    tmp_path: Path,
) -> None:
    coverage = CoverageMatrix(
        test_ids=("alpha",),
        entity_ids=("entity",),
        matrix=csr_matrix([[True]]),
    )

    with pytest.raises(
        TypeError,
        match="directory must be a pathlib.Path",
    ):
        CoverageArtifact(
            directory=cast(Path, "artifact"),
            coverage=coverage,
            metadata={},
        )

    with pytest.raises(
        TypeError,
        match="coverage must be a CoverageMatrix",
    ):
        CoverageArtifact(
            directory=tmp_path,
            coverage=cast(CoverageMatrix, object()),
            metadata={},
        )

    with pytest.raises(
        TypeError,
        match="metadata must be a mapping",
    ):
        CoverageArtifact(
            directory=tmp_path,
            coverage=coverage,
            metadata=cast(Mapping[str, object], []),
        )


@pytest.mark.parametrize(
    ("metadata", "expected_exception"),
    [
        (
            cast(
                Mapping[str, object],
                {1: "invalid-key"},
            ),
            TypeError,
        ),
        (
            {"value": float("nan")},
            ValueError,
        ),
        (
            {"value": {1, 2}},
            TypeError,
        ),
    ],
)
def test_result_constructor_rejects_non_json_metadata(
    tmp_path: Path,
    metadata: Mapping[str, object],
    expected_exception: type[Exception],
) -> None:
    coverage = CoverageMatrix(
        test_ids=("alpha",),
        entity_ids=("entity",),
        matrix=csr_matrix([[True]]),
    )

    with pytest.raises(expected_exception):
        CoverageArtifact(
            directory=tmp_path,
            coverage=coverage,
            metadata=metadata,
        )


def test_loader_rejects_invalid_directory_type() -> None:
    with pytest.raises(
        TypeError,
        match="directory must be a pathlib.Path",
    ):
        load_coverage_artifact(
            cast(Path, "artifact"),
        )


def test_loader_rejects_missing_directory(
    tmp_path: Path,
) -> None:
    with pytest.raises(
        FileNotFoundError,
        match="coverage artifact directory does not exist",
    ):
        load_coverage_artifact(
            tmp_path / "missing",
        )


def test_loader_rejects_symbolic_link_directory(
    tmp_path: Path,
) -> None:
    target = _create_artifact(
        tmp_path,
        name="target",
    )
    link = tmp_path / "link"
    link.symlink_to(
        target,
        target_is_directory=True,
    )

    with pytest.raises(
        ValueError,
        match="directory must not be a symbolic link",
    ):
        load_coverage_artifact(link)


@pytest.mark.parametrize(
    "operation",
    [
        "missing",
        "extra",
        "symlink",
    ],
)
def test_loader_rejects_invalid_file_set(
    tmp_path: Path,
    operation: str,
) -> None:
    directory = _create_artifact(tmp_path)

    if operation == "missing":
        (directory / "entity-ids.json").unlink()
    elif operation == "extra":
        (directory / "unexpected.txt").write_text(
            "unexpected\n",
            encoding="utf-8",
        )
    else:
        original = directory / "metadata.json"
        target = tmp_path / "metadata-target.json"
        original.replace(target)
        original.symlink_to(target)

    with pytest.raises(
        ValueError,
        match="file set does not match schema",
    ):
        load_coverage_artifact(directory)


def test_loader_rejects_checksum_mismatch(
    tmp_path: Path,
) -> None:
    directory = _create_artifact(tmp_path)
    with (directory / "matrix.npz").open("ab") as matrix:
        matrix.write(b"tampered")

    with pytest.raises(
        ValueError,
        match="checksum mismatch: matrix.npz",
    ):
        load_coverage_artifact(directory)


@pytest.mark.parametrize(
    "checksum_contents",
    [
        "malformed-line\n",
        f"{'z' * 64}  matrix.npz\n",
        f"{'a' * 64}  nested/matrix.npz\n",
        (f"{'a' * 64}  matrix.npz\n{'a' * 64}  matrix.npz\n"),
        f"{'a' * 64}  matrix.npz\n",
    ],
)
def test_loader_rejects_invalid_checksum_manifest(
    tmp_path: Path,
    checksum_contents: str,
) -> None:
    directory = _create_artifact(tmp_path)
    (directory / "SHA256SUMS").write_text(
        checksum_contents,
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        load_coverage_artifact(directory)


@pytest.mark.parametrize(
    ("filename", "contents"),
    [
        ("metadata.json", "{"),
        ("test-ids.json", "["),
        ("entity-ids.json", "{invalid"),
    ],
)
def test_loader_rejects_invalid_json(
    tmp_path: Path,
    filename: str,
    contents: str,
) -> None:
    directory = _create_artifact(tmp_path)
    (directory / filename).write_text(
        contents,
        encoding="utf-8",
    )
    _write_checksums(directory)

    with pytest.raises(
        ValueError,
        match=f"invalid JSON file: {filename}",
    ):
        load_coverage_artifact(directory)


def test_loader_rejects_invalid_sparse_matrix(
    tmp_path: Path,
) -> None:
    directory = _create_artifact(tmp_path)
    (directory / "matrix.npz").write_bytes(
        b"not-an-npz-file",
    )
    _write_checksums(directory)

    with pytest.raises(
        ValueError,
        match="invalid sparse coverage matrix",
    ):
        load_coverage_artifact(directory)


def test_loader_rejects_non_csr_matrix(
    tmp_path: Path,
) -> None:
    directory = _create_artifact(tmp_path)
    save_npz(
        directory / "matrix.npz",
        csc_matrix(_valid_matrix()),
    )
    _write_checksums(directory)

    with pytest.raises(
        ValueError,
        match="must use CSR format",
    ):
        load_coverage_artifact(directory)


def test_loader_rejects_non_boolean_matrix(
    tmp_path: Path,
) -> None:
    directory = _create_artifact(tmp_path)
    save_npz(
        directory / "matrix.npz",
        csr_matrix(
            np.array(
                [
                    [1, 0, 1],
                    [0, 1, 0],
                ],
                dtype=np.int64,
            ),
        ),
    )
    _write_checksums(directory)

    with pytest.raises(
        ValueError,
        match="must use Boolean dtype",
    ):
        load_coverage_artifact(directory)


def test_loader_rejects_explicit_sparse_zero(
    tmp_path: Path,
) -> None:
    directory = _create_artifact(tmp_path)
    matrix = csr_matrix(
        (
            np.array(
                [
                    True,
                    False,
                    True,
                    True,
                ],
                dtype=np.bool_,
            ),
            np.array([0, 1, 2, 1]),
            np.array([0, 3, 4]),
        ),
        shape=(2, 3),
    )
    save_npz(
        directory / "matrix.npz",
        matrix,
    )
    _write_checksums(directory)

    with pytest.raises(
        ValueError,
        match="canonical without explicit zeros",
    ):
        load_coverage_artifact(directory)


@pytest.mark.parametrize(
    ("field_name", "value", "message"),
    [
        (
            "schema_version",
            2,
            "unsupported coverage artifact schema version",
        ),
        (
            "status",
            "partial",
            "coverage artifact status must be complete",
        ),
        (
            "artifact_type",
            "unsupported",
            "unsupported coverage artifact type",
        ),
    ],
)
def test_loader_rejects_invalid_top_level_contract(
    tmp_path: Path,
    field_name: str,
    value: object,
    message: str,
) -> None:
    directory = _create_artifact(tmp_path)
    metadata = _read_metadata(directory)
    metadata[field_name] = value
    _rewrite_metadata(directory, metadata)

    with pytest.raises(
        ValueError,
        match=message,
    ):
        load_coverage_artifact(directory)


def test_loader_rejects_unknown_metadata_field(
    tmp_path: Path,
) -> None:
    directory = _create_artifact(tmp_path)
    metadata = _read_metadata(directory)
    metadata["unexpected"] = True
    _rewrite_metadata(directory, metadata)

    with pytest.raises(
        ValueError,
        match="metadata fields do not match schema",
    ):
        load_coverage_artifact(directory)


@pytest.mark.parametrize(
    ("section_name", "field_name", "value", "message"),
    [
        (
            "source",
            "replay_result_schema_version",
            0,
            "replay result schema version must be positive",
        ),
        (
            "eligibility_contract",
            "outcome_matches_manifest",
            False,
            "eligible rows must require manifest outcome agreement",
        ),
        (
            "eligibility_contract",
            "minimum_covered_entities",
            2,
            "minimum covered entities must equal one",
        ),
        (
            "matrix",
            "file",
            "other.npz",
            "metadata.matrix.file does not match artifact",
        ),
        (
            "matrix",
            "n_tests",
            3,
            "metadata.matrix.n_tests does not match artifact",
        ),
        (
            "matrix",
            "density",
            0.25,
            "metadata.matrix.density does not match artifact",
        ),
    ],
)
def test_loader_rejects_inconsistent_nested_contract(
    tmp_path: Path,
    section_name: str,
    field_name: str,
    value: object,
    message: str,
) -> None:
    directory = _create_artifact(tmp_path)
    metadata = _read_metadata(directory)
    section = _mapping(metadata[section_name])
    section[field_name] = value
    _rewrite_metadata(directory, metadata)

    with pytest.raises(
        ValueError,
        match=message,
    ):
        load_coverage_artifact(directory)


@pytest.mark.parametrize(
    ("field_name", "value", "message"),
    [
        (
            "included_case_count",
            1,
            "included case count does not match coverage rows",
        ),
        (
            "excluded_case_count",
            1,
            "excluded case count does not match exclusions",
        ),
        (
            "manifest_case_count",
            5,
            "manifest case count does not match",
        ),
    ],
)
def test_loader_rejects_inconsistent_case_counts(
    tmp_path: Path,
    field_name: str,
    value: object,
    message: str,
) -> None:
    directory = _create_artifact(tmp_path)
    metadata = _read_metadata(directory)
    metadata[field_name] = value
    _rewrite_metadata(directory, metadata)

    with pytest.raises(
        ValueError,
        match=message,
    ):
        load_coverage_artifact(directory)


@pytest.mark.parametrize(
    ("field_name", "value", "message"),
    [
        (
            "row_index",
            2,
            "row indices must be contiguous",
        ),
        (
            "test_id",
            "org.example.OtherTest",
            "row test identifiers do not match",
        ),
        (
            "covered_entities",
            1,
            "row coverage count does not match",
        ),
        (
            "output_key",
            "003-beta",
            "output keys must be unique",
        ),
    ],
)
def test_loader_rejects_inconsistent_row_metadata(
    tmp_path: Path,
    field_name: str,
    value: object,
    message: str,
) -> None:
    directory = _create_artifact(tmp_path)
    metadata = _read_metadata(directory)
    rows = _list(metadata["rows"])
    first_row = _mapping(rows[0])
    first_row[field_name] = value
    _rewrite_metadata(directory, metadata)

    with pytest.raises(
        ValueError,
        match=message,
    ):
        load_coverage_artifact(directory)


@pytest.mark.parametrize(
    ("field_name", "value", "message"),
    [
        (
            "reason",
            "unsupported",
            "unsupported coverage exclusion reason",
        ),
        (
            "covered_entities",
            1,
            "zero-coverage exclusion must record zero",
        ),
        (
            "test_id",
            "org.example.AlphaTest",
            "test identifiers must be unique",
        ),
        (
            "output_key",
            "000-alpha",
            "output keys must be unique",
        ),
    ],
)
def test_loader_rejects_inconsistent_exclusion_metadata(
    tmp_path: Path,
    field_name: str,
    value: object,
    message: str,
) -> None:
    directory = _create_artifact(tmp_path)
    metadata = _read_metadata(directory)
    exclusions = _list(metadata["exclusions"])
    second_exclusion = _mapping(exclusions[1])
    second_exclusion[field_name] = value
    _rewrite_metadata(directory, metadata)

    with pytest.raises(
        ValueError,
        match=message,
    ):
        load_coverage_artifact(directory)


@pytest.mark.parametrize(
    ("collection_name", "first_index", "second_index", "message"),
    [
        (
            "rows",
            3,
            0,
            "included manifest indices must be increasing",
        ),
        (
            "exclusions",
            2,
            1,
            "excluded manifest indices must be increasing",
        ),
        (
            "exclusions",
            1,
            1,
            "manifest indices must be complete and unique",
        ),
    ],
)
def test_loader_rejects_invalid_manifest_index_contract(
    tmp_path: Path,
    collection_name: str,
    first_index: int,
    second_index: int,
    message: str,
) -> None:
    directory = _create_artifact(tmp_path)
    metadata = _read_metadata(directory)
    collection = _list(metadata[collection_name])
    first = _mapping(collection[0])
    second = _mapping(collection[1])
    first["manifest_index"] = first_index
    second["manifest_index"] = second_index
    _rewrite_metadata(directory, metadata)

    with pytest.raises(
        ValueError,
        match=message,
    ):
        load_coverage_artifact(directory)


@pytest.mark.parametrize(
    ("filename", "values"),
    [
        (
            "test-ids.json",
            [
                " org.example.AlphaTest",
                "org.example.BetaTest",
            ],
        ),
        (
            "entity-ids.json",
            [
                " org/example/Subject.java:10",
                "org/example/Subject.java:20",
                "org/example/Subject.java:30",
            ],
        ),
    ],
)
def test_loader_rejects_non_normalized_identifiers(
    tmp_path: Path,
    filename: str,
    values: list[str],
) -> None:
    directory = _create_artifact(tmp_path)
    _write_json(
        directory / filename,
        values,
    )
    _write_checksums(directory)

    with pytest.raises(
        ValueError,
        match="serialized .* identifiers must be normalized",
    ):
        load_coverage_artifact(directory)


def test_schema_version_is_public() -> None:
    assert COVERAGE_ARTIFACT_SCHEMA_VERSION == 1


def _set_nested_value(
    metadata: dict[str, object],
    path: tuple[str | int, ...],
    value: object,
) -> None:
    current: object = metadata

    for component in path[:-1]:
        if isinstance(component, str):
            current = _mapping(current)[component]
        else:
            current = _list(current)[component]

    final_component = path[-1]
    if isinstance(final_component, str):
        _mapping(current)[final_component] = value
    else:
        _list(current)[final_component] = value


@pytest.mark.parametrize(
    (
        "path",
        "value",
        "expected_exception",
        "message",
    ),
    [
        (
            ("source",),
            [],
            TypeError,
            "metadata.source must be a JSON object",
        ),
        (
            ("rows",),
            {},
            TypeError,
            "metadata.rows must be a JSON array",
        ),
        (
            ("source", "job_id"),
            7,
            TypeError,
            "metadata.source.job_id must be a string",
        ),
        (
            ("source", "job_id"),
            "",
            ValueError,
            "metadata.source.job_id must not be empty",
        ),
        (
            ("source", "job_id"),
            " job-fixture ",
            ValueError,
            "metadata.source.job_id must be normalized",
        ),
        (
            ("manifest_case_count",),
            True,
            TypeError,
            "metadata.manifest_case_count must be a non-negative integer",
        ),
        (
            ("manifest_case_count",),
            -1,
            TypeError,
            "metadata.manifest_case_count must be a non-negative integer",
        ),
        (
            (
                "eligibility_contract",
                "outcome_matches_manifest",
            ),
            1,
            TypeError,
            "metadata.eligibility_contract.outcome_matches_manifest must be a boolean",
        ),
        (
            ("matrix", "density"),
            "0.5",
            TypeError,
            "metadata.matrix.density must be a number",
        ),
        (
            ("matrix", "density"),
            True,
            TypeError,
            "metadata.matrix.density must be a number",
        ),
        (
            ("matrix", "density"),
            float("inf"),
            ValueError,
            "metadata.matrix.density must be finite",
        ),
        (
            (
                "rows",
                0,
                "evidence_manifest_sha256",
            ),
            "A" * 64,
            ValueError,
            "must be a lowercase SHA-256 digest",
        ),
    ],
)
def test_loader_rejects_invalid_metadata_value(
    tmp_path: Path,
    path: tuple[str | int, ...],
    value: object,
    expected_exception: type[Exception],
    message: str,
) -> None:
    directory = _create_artifact(tmp_path)
    metadata = _read_metadata(directory)
    _set_nested_value(
        metadata,
        path,
        value,
    )
    _rewrite_metadata(directory, metadata)

    with pytest.raises(
        expected_exception,
        match=re.escape(message),
    ):
        load_coverage_artifact(directory)
