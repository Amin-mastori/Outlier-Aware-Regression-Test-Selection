"""Tests for per-test coverage replay manifests."""

from __future__ import annotations

import csv
from dataclasses import FrozenInstanceError
from pathlib import Path, PurePosixPath

import pytest

from outlier_aware_rts.data import (
    PerTestCoverageCase,
    load_per_test_coverage_manifest,
)

FIELDS = (
    "index",
    "test_name",
    "source_path",
    "recorded_duration_seconds",
    "recorded_test_methods",
    "recorded_failures",
    "recorded_errors",
    "recorded_skipped",
    "recorded_failed",
)


def _case(
    *,
    index: int = 0,
    test_name: str = "org.example.HttpStreamingFilterTest",
    source_path: PurePosixPath | None = None,
    recorded_duration_seconds: float = 1.464,
    recorded_test_methods: int = 1,
    recorded_failures: int = 0,
    recorded_errors: int = 0,
    recorded_skipped: int = 0,
    recorded_failed: bool = False,
) -> PerTestCoverageCase:
    resolved_source_path = source_path or PurePosixPath(
        "src/test/java/org/example/HttpStreamingFilterTest.java",
    )
    return PerTestCoverageCase(
        index=index,
        test_name=test_name,
        source_path=resolved_source_path,
        recorded_duration_seconds=recorded_duration_seconds,
        recorded_test_methods=recorded_test_methods,
        recorded_failures=recorded_failures,
        recorded_errors=recorded_errors,
        recorded_skipped=recorded_skipped,
        recorded_failed=recorded_failed,
    )


def _row(**overrides: str) -> dict[str, str]:
    row = {
        "index": "0",
        "test_name": "org.example.HttpStreamingFilterTest",
        "source_path": "src/test/java/org/example/HttpStreamingFilterTest.java",
        "recorded_duration_seconds": "1.464",
        "recorded_test_methods": "1",
        "recorded_failures": "0",
        "recorded_errors": "0",
        "recorded_skipped": "0",
        "recorded_failed": "False",
    }
    row.update(overrides)
    return row


def _write_manifest(
    path: Path,
    rows: list[dict[str, str]],
    *,
    fields: tuple[str, ...] = FIELDS,
) -> None:
    with path.open(
        mode="w",
        encoding="utf-8",
        newline="",
    ) as manifest_file:
        writer = csv.DictWriter(
            manifest_file,
            fieldnames=fields,
        )
        writer.writeheader()
        writer.writerows(rows)


def test_loads_ordered_manifest_and_builds_stable_output_keys(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "tests.csv"
    _write_manifest(
        manifest_path,
        [
            _row(),
            _row(
                index="1",
                test_name="org.example.MitmWithEncryptedUDTChainedProxyTest",
                source_path=("src/test/java/org/example/MitmWithEncryptedUDTChainedProxyTest.java"),
                recorded_duration_seconds="4.35",
                recorded_test_methods="6",
            ),
        ],
    )

    manifest = load_per_test_coverage_manifest(manifest_path)

    assert manifest.n_cases == 2
    assert manifest.test_ids == (
        "org.example.HttpStreamingFilterTest",
        "org.example.MitmWithEncryptedUDTChainedProxyTest",
    )
    assert manifest.cases[0].output_key == "000-http-streaming-filter"
    assert manifest.cases[1].output_key == "001-mitm-with-encrypted-udt-chained-proxy"
    assert manifest.cases[0].recorded_duration_seconds == pytest.approx(1.464)


def test_manifest_and_cases_are_immutable(tmp_path: Path) -> None:
    manifest_path = tmp_path / "tests.csv"
    _write_manifest(manifest_path, [_row()])
    manifest = load_per_test_coverage_manifest(manifest_path)

    with pytest.raises(FrozenInstanceError):
        manifest.cases = ()  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        manifest.cases[0].test_name = "org.example.OtherTest"  # type: ignore[misc]


@pytest.mark.parametrize(
    "fields",
    [
        FIELDS[:-1],
        (*FIELDS, "unexpected"),
        tuple(reversed(FIELDS)),
    ],
)
def test_rejects_unexpected_header(
    tmp_path: Path,
    fields: tuple[str, ...],
) -> None:
    manifest_path = tmp_path / "tests.csv"
    _write_manifest(
        manifest_path,
        [],
        fields=fields,
    )

    with pytest.raises(
        ValueError,
        match="unexpected CSV header",
    ):
        load_per_test_coverage_manifest(manifest_path)


def test_rejects_empty_manifest(tmp_path: Path) -> None:
    manifest_path = tmp_path / "tests.csv"
    _write_manifest(manifest_path, [])

    with pytest.raises(
        ValueError,
        match="must not be empty",
    ):
        load_per_test_coverage_manifest(manifest_path)


def test_rejects_extra_csv_fields(tmp_path: Path) -> None:
    manifest_path = tmp_path / "tests.csv"
    _write_manifest(manifest_path, [_row()])
    with manifest_path.open(
        mode="a",
        encoding="utf-8",
        newline="",
    ) as manifest_file:
        manifest_file.write(
            "1,org.example.OtherTest,"
            "src/test/java/org/example/OtherTest.java,"
            "1.0,1,0,0,0,False,unexpected\n",
        )

    with pytest.raises(
        ValueError,
        match="contains extra CSV fields",
    ):
        load_per_test_coverage_manifest(manifest_path)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"index": "-1"}, "index must be a non-negative integer"),
        ({"index": "01"}, "index must be a non-negative integer"),
        ({"test_name": "HttpStreamingFilterTest"}, "fully qualified Java"),
        (
            {"source_path": "../HttpStreamingFilterTest.java"},
            "safe repository-relative",
        ),
        (
            {"source_path": "src/test/java/org/example/OtherTest.java"},
            "does not match test_name",
        ),
        (
            {"recorded_duration_seconds": "invalid"},
            "must be a floating-point number",
        ),
        ({"recorded_duration_seconds": "nan"}, "must be finite"),
        ({"recorded_duration_seconds": "-0.1"}, "must be non-negative"),
        ({"recorded_test_methods": "0"}, "must be positive"),
        ({"recorded_failures": "-1"}, "must be a non-negative integer"),
        (
            {
                "recorded_test_methods": "1",
                "recorded_failures": "1",
                "recorded_skipped": "1",
                "recorded_failed": "True",
            },
            "outcome counts exceed",
        ),
        ({"recorded_failed": "true"}, "either 'True' or 'False'"),
        (
            {
                "recorded_failures": "1",
                "recorded_failed": "False",
            },
            "does not match failure and error counts",
        ),
        ({"test_name": ""}, "test_name must not be empty"),
        ({"test_name": " org.example.HttpStreamingFilterTest"}, "whitespace"),
    ],
)
def test_rejects_invalid_row_values(
    tmp_path: Path,
    overrides: dict[str, str],
    message: str,
) -> None:
    manifest_path = tmp_path / "tests.csv"
    _write_manifest(
        manifest_path,
        [_row(**overrides)],
    )

    with pytest.raises(
        ValueError,
        match=message,
    ):
        load_per_test_coverage_manifest(manifest_path)


@pytest.mark.parametrize(
    "indices",
    [
        ("1",),
        ("0", "2"),
        ("1", "0"),
    ],
)
def test_rejects_non_contiguous_or_reordered_indices(
    tmp_path: Path,
    indices: tuple[str, ...],
) -> None:
    manifest_path = tmp_path / "tests.csv"
    rows = [
        _row(
            index=index,
            test_name=f"org.example.Case{position}Test",
            source_path=f"src/test/java/org/example/Case{position}Test.java",
        )
        for position, index in enumerate(indices)
    ]
    _write_manifest(manifest_path, rows)

    with pytest.raises(
        ValueError,
        match="ordered and contiguous",
    ):
        load_per_test_coverage_manifest(manifest_path)


def test_rejects_duplicate_test_identifiers(tmp_path: Path) -> None:
    manifest_path = tmp_path / "tests.csv"
    _write_manifest(
        manifest_path,
        [
            _row(),
            _row(index="1"),
        ],
    )

    with pytest.raises(
        ValueError,
        match="test_name values must be unique",
    ):
        load_per_test_coverage_manifest(manifest_path)


def test_accepts_failed_skipped_and_inner_class_records(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "tests.csv"
    _write_manifest(
        manifest_path,
        [
            _row(
                test_name="org.example.OuterTest$NestedTest",
                source_path="src/test/java/org/example/OuterTest.java",
                recorded_test_methods="3",
                recorded_failures="1",
                recorded_skipped="1",
                recorded_failed="True",
            ),
        ],
    )

    manifest = load_per_test_coverage_manifest(manifest_path)

    assert manifest.cases[0].recorded_failed is True
    assert manifest.cases[0].recorded_failures == 1
    assert manifest.cases[0].recorded_skipped == 1
    assert manifest.cases[0].output_key == "000-outer-test-nested"


def test_direct_case_contract_rejects_invalid_values() -> None:
    with pytest.raises(
        ValueError,
        match="index must be non-negative",
    ):
        _case(index=-1)

    with pytest.raises(
        ValueError,
        match="recorded_duration_seconds must be finite",
    ):
        _case(recorded_duration_seconds=float("nan"))

    with pytest.raises(
        ValueError,
        match="recorded_duration_seconds must be non-negative",
    ):
        _case(recorded_duration_seconds=-0.1)

    with pytest.raises(
        ValueError,
        match="recorded outcome counts must be non-negative",
    ):
        _case(recorded_failures=-1)


def test_output_key_handles_literal_test_and_non_test_class_names() -> None:
    literal_test = _case(
        test_name="org.example.Test",
        source_path=PurePosixPath("src/test/java/org/example/Test.java"),
    )
    non_test = _case(
        test_name="org.example.Check",
        source_path=PurePosixPath("src/test/java/org/example/Check.java"),
    )

    assert literal_test.output_key == "000-test"
    assert non_test.output_key == "000-check"


def test_rejects_manifest_row_with_missing_fields(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "missing-fields.csv"
    manifest_path.write_text(
        ",".join(FIELDS)
        + "\n"
        + "0,org.example.HttpStreamingFilterTest,"
        + "src/test/java/org/example/HttpStreamingFilterTest.java\n",
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="is missing field",
    ):
        load_per_test_coverage_manifest(manifest_path)
