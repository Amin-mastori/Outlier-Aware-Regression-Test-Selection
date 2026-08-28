"""Unit tests for the validated sparse coverage representation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import FrozenInstanceError
from typing import Literal, cast

import numpy as np
import pytest
from scipy.sparse import csc_matrix, csr_matrix

from outlier_aware_rts.data import CoverageMatrix

IdentifierField = Literal["test_ids", "entity_ids"]


def _valid_coverage() -> CoverageMatrix:
    """Create a valid contract containing one empty coverage row."""

    return CoverageMatrix(
        test_ids=("test-a", "test-b", "test-c"),
        entity_ids=("entity-1", "entity-2", "entity-3"),
        matrix=csr_matrix(
            [
                [1, 0, 1],
                [0, 0, 0],
                [0, 1, 0],
            ]
        ),
    )


def _coverage_with_identifiers(
    field_name: IdentifierField,
    identifiers: Sequence[str],
) -> CoverageMatrix:
    """Construct a contract with one selected identifier collection."""

    if field_name == "test_ids":
        return CoverageMatrix(
            test_ids=identifiers,
            entity_ids=("entity-1",),
            matrix=csr_matrix((1, 1)),
        )

    return CoverageMatrix(
        test_ids=("test-a",),
        entity_ids=identifiers,
        matrix=csr_matrix((1, 1)),
    )


def test_accepts_binary_csr_and_empty_rows() -> None:
    coverage = _valid_coverage()

    assert coverage.test_ids == ("test-a", "test-b", "test-c")
    assert coverage.entity_ids == ("entity-1", "entity-2", "entity-3")
    assert coverage.matrix.shape == (3, 3)
    assert coverage.matrix.dtype == np.dtype(np.bool_)
    assert coverage.matrix.getrow(1).nnz == 0
    assert coverage.matrix.has_canonical_format
    assert coverage.n_tests == 3
    assert coverage.n_entities == 3


def test_strips_identifier_whitespace() -> None:
    coverage = CoverageMatrix(
        test_ids=(" test-a ",),
        entity_ids=(" entity-1 ",),
        matrix=csr_matrix([[1]]),
    )

    assert coverage.test_ids == ("test-a",)
    assert coverage.entity_ids == ("entity-1",)


@pytest.mark.parametrize("field_name", ["test_ids", "entity_ids"])
@pytest.mark.parametrize(
    "identifiers",
    [
        (),
        ("",),
        ("   ",),
        ("duplicate", "duplicate"),
    ],
)
def test_rejects_invalid_identifier_collections(
    field_name: IdentifierField,
    identifiers: tuple[str, ...],
) -> None:
    with pytest.raises(ValueError, match=field_name):
        _coverage_with_identifiers(field_name, identifiers)


@pytest.mark.parametrize("field_name", ["test_ids", "entity_ids"])
def test_rejects_identifier_collection_supplied_as_string(
    field_name: IdentifierField,
) -> None:
    with pytest.raises(TypeError, match=field_name):
        _coverage_with_identifiers(field_name, "invalid")


@pytest.mark.parametrize("field_name", ["test_ids", "entity_ids"])
def test_rejects_non_string_identifiers(
    field_name: IdentifierField,
) -> None:
    identifiers = cast(Sequence[str], [1])

    with pytest.raises(TypeError, match=field_name):
        _coverage_with_identifiers(field_name, identifiers)


def test_rejects_non_csr_matrix() -> None:
    matrix = cast(csr_matrix, csc_matrix([[1]]))

    with pytest.raises(TypeError, match="csr_matrix"):
        CoverageMatrix(
            test_ids=("test-a",),
            entity_ids=("entity-1",),
            matrix=matrix,
        )


@pytest.mark.parametrize("shape", [(1, 2), (2, 1)])
def test_rejects_shape_mismatch(shape: tuple[int, int]) -> None:
    with pytest.raises(ValueError, match="matrix shape"):
        CoverageMatrix(
            test_ids=("test-a",),
            entity_ids=("entity-1",),
            matrix=csr_matrix(shape),
        )


@pytest.mark.parametrize("value", [np.nan, np.inf, -np.inf])
def test_rejects_non_finite_values(value: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        CoverageMatrix(
            test_ids=("test-a",),
            entity_ids=("entity-1",),
            matrix=csr_matrix([[value]]),
        )


@pytest.mark.parametrize("value", [-1.0, 0.5, 2.0])
def test_rejects_non_binary_values(value: float) -> None:
    with pytest.raises(ValueError, match="binary"):
        CoverageMatrix(
            test_ids=("test-a",),
            entity_ids=("entity-1",),
            matrix=csr_matrix([[value]]),
        )


def test_rejects_duplicate_sparse_coordinates() -> None:
    matrix = csr_matrix(
        (
            np.array([1, 1]),
            np.array([0, 0]),
            np.array([0, 2]),
        ),
        shape=(1, 1),
    )

    with pytest.raises(ValueError, match="duplicate coordinates"):
        CoverageMatrix(
            test_ids=("test-a",),
            entity_ids=("entity-1",),
            matrix=matrix,
        )


def test_eliminates_explicit_sparse_zeros() -> None:
    matrix = csr_matrix(
        (
            np.array([1, 0]),
            np.array([0, 1]),
            np.array([0, 2]),
        ),
        shape=(1, 2),
    )

    coverage = CoverageMatrix(
        test_ids=("test-a",),
        entity_ids=("entity-1", "entity-2"),
        matrix=matrix,
    )

    assert coverage.matrix.nnz == 1
    assert coverage.matrix[0, 0]
    assert not coverage.matrix[0, 1]


def test_sorts_sparse_column_indices() -> None:
    matrix = csr_matrix(
        (
            np.array([1, 1]),
            np.array([2, 0]),
            np.array([0, 2]),
        ),
        shape=(1, 3),
    )

    coverage = CoverageMatrix(
        test_ids=("test-a",),
        entity_ids=("entity-1", "entity-2", "entity-3"),
        matrix=matrix,
    )

    np.testing.assert_array_equal(
        coverage.matrix.indices,
        np.array([0, 2]),
    )
    assert coverage.matrix.has_sorted_indices


def test_copies_input_matrix() -> None:
    matrix = csr_matrix([[1]])

    coverage = CoverageMatrix(
        test_ids=("test-a",),
        entity_ids=("entity-1",),
        matrix=matrix,
    )

    matrix.data[0] = 0

    assert coverage.matrix[0, 0]


def test_makes_internal_csr_buffers_read_only() -> None:
    coverage = _valid_coverage()

    assert not coverage.matrix.data.flags.writeable
    assert not coverage.matrix.indices.flags.writeable
    assert not coverage.matrix.indptr.flags.writeable


def test_prevents_attribute_reassignment() -> None:
    coverage = _valid_coverage()
    attribute_name = "test_ids"

    with pytest.raises(FrozenInstanceError):
        setattr(coverage, attribute_name, ("replacement",))


def test_accepts_matching_test_order() -> None:
    coverage = _valid_coverage()

    coverage.require_test_order(
        (" test-a ", "test-b", "test-c"),
    )


def test_rejects_mismatched_test_order() -> None:
    coverage = _valid_coverage()

    with pytest.raises(ValueError, match="row order"):
        coverage.require_test_order(
            ("test-b", "test-a", "test-c"),
        )
