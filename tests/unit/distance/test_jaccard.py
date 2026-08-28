"""Unit tests for sparse pairwise Jaccard distances."""

from __future__ import annotations

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.sparse import csr_matrix

from outlier_aware_rts.data import CoverageMatrix
from outlier_aware_rts.distance import pairwise_jaccard_distance


def _make_coverage(
    matrix: NDArray[np.bool_],
) -> CoverageMatrix:
    """Create a validated coverage contract from a dense test fixture."""

    n_tests = matrix.shape[0]
    n_entities = matrix.shape[1]

    return CoverageMatrix(
        test_ids=tuple(f"test-{index}" for index in range(n_tests)),
        entity_ids=tuple(f"entity-{index}" for index in range(n_entities)),
        matrix=csr_matrix(matrix),
    )


def _reference_jaccard_distance(
    matrix: NDArray[np.bool_],
) -> NDArray[np.float64]:
    """Compute a small independent set-based reference matrix."""

    n_tests = matrix.shape[0]
    distances = np.zeros(
        (n_tests, n_tests),
        dtype=np.float64,
    )

    for left_index in range(n_tests):
        left = set(np.flatnonzero(matrix[left_index]).tolist())

        for right_index in range(n_tests):
            right = set(np.flatnonzero(matrix[right_index]).tolist())
            union = left | right

            if union:
                similarity = len(left & right) / len(union)
                distances[left_index, right_index] = 1.0 - similarity

    return distances


def test_matches_hand_calculated_distances() -> None:
    matrix = np.array(
        [
            [1, 1, 0, 0],
            [1, 0, 1, 0],
            [1, 1, 0, 0],
            [0, 0, 0, 0],
            [0, 0, 0, 0],
        ],
        dtype=np.bool_,
    )

    expected = np.array(
        [
            [0.0, 2.0 / 3.0, 0.0, 1.0, 1.0],
            [2.0 / 3.0, 0.0, 2.0 / 3.0, 1.0, 1.0],
            [0.0, 2.0 / 3.0, 0.0, 1.0, 1.0],
            [1.0, 1.0, 1.0, 0.0, 0.0],
            [1.0, 1.0, 1.0, 0.0, 0.0],
        ],
        dtype=np.float64,
    )

    distances = pairwise_jaccard_distance(_make_coverage(matrix))

    np.testing.assert_allclose(
        distances,
        expected,
    )


def test_returns_a_valid_distance_matrix() -> None:
    matrix = np.array(
        [
            [1, 0, 1],
            [1, 1, 0],
            [0, 0, 0],
        ],
        dtype=np.bool_,
    )

    distances = pairwise_jaccard_distance(_make_coverage(matrix))

    assert distances.shape == (3, 3)
    assert distances.dtype == np.dtype(np.float64)
    assert np.isfinite(distances).all()
    assert np.logical_and(
        distances >= 0.0,
        distances <= 1.0,
    ).all()

    np.testing.assert_allclose(
        distances,
        distances.T,
    )
    np.testing.assert_array_equal(
        np.diag(distances),
        np.zeros(3),
    )


def test_matches_independent_set_based_reference() -> None:
    random_generator = np.random.default_rng(20260828)
    matrix = random_generator.random((8, 11)) < 0.35

    matrix[0] = False
    matrix[1] = False

    expected = _reference_jaccard_distance(matrix)
    observed = pairwise_jaccard_distance(_make_coverage(matrix))

    np.testing.assert_allclose(
        observed,
        expected,
    )


def test_defines_two_empty_rows_as_identical() -> None:
    matrix = np.zeros(
        (2, 4),
        dtype=np.bool_,
    )

    distances = pairwise_jaccard_distance(_make_coverage(matrix))

    np.testing.assert_array_equal(
        distances,
        np.zeros((2, 2)),
    )


def test_defines_empty_to_non_empty_distance_as_one() -> None:
    matrix = np.array(
        [
            [0, 0, 0],
            [1, 0, 1],
        ],
        dtype=np.bool_,
    )

    distances = pairwise_jaccard_distance(_make_coverage(matrix))

    assert distances[0, 1] == 1.0
    assert distances[1, 0] == 1.0


def test_uses_wide_integer_counts_without_overflow() -> None:
    matrix = np.ones(
        (2, 300),
        dtype=np.bool_,
    )
    matrix[1, -1] = False

    distances = pairwise_jaccard_distance(_make_coverage(matrix))

    assert distances[0, 1] == pytest.approx(1.0 / 300.0)
    assert distances[1, 0] == pytest.approx(1.0 / 300.0)


def test_does_not_mutate_validated_coverage() -> None:
    matrix = np.array(
        [
            [1, 0, 1],
            [0, 1, 0],
        ],
        dtype=np.bool_,
    )
    coverage = _make_coverage(matrix)
    before = coverage.matrix.toarray()

    pairwise_jaccard_distance(coverage)

    np.testing.assert_array_equal(
        coverage.matrix.toarray(),
        before,
    )
    assert not coverage.matrix.data.flags.writeable
    assert not coverage.matrix.indices.flags.writeable
    assert not coverage.matrix.indptr.flags.writeable
