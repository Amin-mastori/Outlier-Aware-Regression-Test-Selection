"""Validated sparse coverage representation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy.sparse import csr_matrix


def _normalize_identifiers(
    values: Sequence[str],
    *,
    field_name: str,
) -> tuple[str, ...]:
    """Normalize identifiers and reject invalid collections."""

    if isinstance(values, str):
        raise TypeError(f"{field_name} must be a sequence of strings")

    normalized: list[str] = []

    for value in values:
        if not isinstance(value, str):
            raise TypeError(f"{field_name} must contain only strings")

        identifier = value.strip()
        if not identifier:
            raise ValueError(f"{field_name} must not contain empty identifiers")

        normalized.append(identifier)

    if not normalized:
        raise ValueError(f"{field_name} must not be empty")

    if len(normalized) != len(set(normalized)):
        raise ValueError(f"{field_name} must contain unique identifiers")

    return tuple(normalized)


@dataclass(frozen=True, slots=True, init=False, eq=False)
class CoverageMatrix:
    """Canonical binary CSR coverage matrix with stable identifiers.

    Rows correspond to test identifiers and columns correspond to covered
    entities. Empty coverage rows are valid, but identifier collections and
    matrix dimensions must remain consistent.
    """

    test_ids: tuple[str, ...]
    entity_ids: tuple[str, ...]
    matrix: csr_matrix = field(repr=False)

    def __init__(
        self,
        *,
        test_ids: Sequence[str],
        entity_ids: Sequence[str],
        matrix: csr_matrix,
    ) -> None:
        """Validate and copy a sparse coverage matrix."""

        normalized_test_ids = _normalize_identifiers(
            test_ids,
            field_name="test_ids",
        )
        normalized_entity_ids = _normalize_identifiers(
            entity_ids,
            field_name="entity_ids",
        )

        if not isinstance(matrix, csr_matrix):
            raise TypeError("matrix must be a scipy.sparse.csr_matrix")

        normalized_matrix = matrix.copy()
        normalized_matrix.check_format(full_check=True)

        expected_shape = (
            len(normalized_test_ids),
            len(normalized_entity_ids),
        )
        if normalized_matrix.shape != expected_shape:
            raise ValueError("matrix shape must match the number of test and entity identifiers")

        stored_values = normalized_matrix.data

        if not np.isfinite(stored_values).all():
            raise ValueError("coverage matrix values must be finite")

        binary_values = np.logical_or(
            stored_values == 0,
            stored_values == 1,
        )
        if not binary_values.all():
            raise ValueError("coverage matrix values must be binary")

        normalized_matrix.eliminate_zeros()
        normalized_matrix.sum_duplicates()

        if not np.equal(normalized_matrix.data, 1).all():
            raise ValueError("coverage matrix must not contain duplicate coordinates")

        normalized_matrix.sort_indices()
        normalized_matrix = normalized_matrix.astype(
            np.bool_,
            copy=False,
        )

        normalized_matrix.data.flags.writeable = False
        normalized_matrix.indices.flags.writeable = False
        normalized_matrix.indptr.flags.writeable = False

        object.__setattr__(self, "test_ids", normalized_test_ids)
        object.__setattr__(self, "entity_ids", normalized_entity_ids)
        object.__setattr__(self, "matrix", normalized_matrix)

    @property
    def n_tests(self) -> int:
        """Return the number of coverage rows."""

        return len(self.test_ids)

    @property
    def n_entities(self) -> int:
        """Return the number of covered entities."""

        return len(self.entity_ids)

    def require_test_order(
        self,
        expected_test_ids: Sequence[str],
    ) -> None:
        """Require coverage rows to match an external test-feature order."""

        normalized_expected_ids = _normalize_identifiers(
            expected_test_ids,
            field_name="expected_test_ids",
        )

        if normalized_expected_ids != self.test_ids:
            raise ValueError("coverage row order does not match the test-feature order")
