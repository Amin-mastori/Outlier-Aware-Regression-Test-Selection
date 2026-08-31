"""Tests for deterministic JaCoCo line-coverage ingestion."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from outlier_aware_rts.data import build_jacoco_line_coverage_matrix

Line = tuple[str, str, str | None, str | None, str | None]


def _write_report(
    path: Path,
    lines: Sequence[Line],
    *,
    root_tag: str = "report",
    counter_count: int = 1,
    counter_override: tuple[int, int] | None = None,
) -> None:
    root = ET.Element(root_tag, {"name": "LittleProxy"})
    packages: dict[str, ET.Element] = {}
    sources: dict[tuple[str, str], ET.Element] = {}
    observed_missed = 0
    observed_covered = 0

    for package_name, source_name, number, missed, covered in lines:
        package = packages.setdefault(
            package_name,
            ET.SubElement(
                root,
                "package",
                {"name": package_name},
            ),
        )
        source_key = (package_name, source_name)
        source = sources.setdefault(
            source_key,
            ET.SubElement(
                package,
                "sourcefile",
                {"name": source_name},
            ),
        )
        attributes = {}
        for name, value in (
            ("nr", number),
            ("mi", missed),
            ("ci", covered),
        ):
            if value is not None:
                attributes[name] = value
        ET.SubElement(source, "line", attributes)

        if missed is not None and covered is not None:
            try:
                missed_value = int(missed)
                covered_value = int(covered)
            except ValueError:
                continue
            if covered_value > 0:
                observed_covered += 1
            elif missed_value > 0:
                observed_missed += 1

    counter_values = counter_override or (
        observed_missed,
        observed_covered,
    )
    for _ in range(counter_count):
        ET.SubElement(
            root,
            "counter",
            {
                "type": "LINE",
                "missed": str(counter_values[0]),
                "covered": str(counter_values[1]),
            },
        )

    ET.ElementTree(root).write(
        path,
        encoding="unicode",
    )


def _valid_lines() -> tuple[Line, ...]:
    return (
        ("org/example", "Alpha.java", "10", "0", "3"),
        ("org/example", "Alpha.java", "20", "2", "0"),
        ("org/example", "Beta.java", "7", "0", "1"),
    )


def test_builds_binary_matrix_with_stable_line_entities(
    tmp_path: Path,
) -> None:
    first_report = tmp_path / "first.xml"
    second_report = tmp_path / "second.xml"
    _write_report(
        first_report,
        _valid_lines(),
    )
    _write_report(
        second_report,
        (
            ("org/example", "Beta.java", "7", "1", "0"),
            ("org/example", "Alpha.java", "20", "0", "2"),
            ("org/example", "Alpha.java", "10", "3", "0"),
        ),
    )

    coverage = build_jacoco_line_coverage_matrix(
        test_ids=("test-a", "test-b"),
        report_paths=(first_report, second_report),
    )

    assert coverage.test_ids == ("test-a", "test-b")
    assert coverage.entity_ids == (
        "org/example/Alpha.java:10",
        "org/example/Alpha.java:20",
        "org/example/Beta.java:7",
    )
    np.testing.assert_array_equal(
        coverage.matrix.toarray(),
        np.array(
            [
                [True, False, True],
                [False, True, False],
            ],
            dtype=np.bool_,
        ),
    )


def test_accepts_empty_coverage_row(tmp_path: Path) -> None:
    report_path = tmp_path / "empty-row.xml"
    _write_report(
        report_path,
        (
            ("org/example", "Alpha.java", "10", "3", "0"),
            ("org/example", "Alpha.java", "20", "2", "0"),
        ),
    )

    coverage = build_jacoco_line_coverage_matrix(
        test_ids=("test-a",),
        report_paths=(report_path,),
    )

    assert coverage.matrix.nnz == 0


@pytest.mark.parametrize(
    "report_paths",
    [
        "report.xml",
        Path("report.xml"),
        b"report.xml",
    ],
)
def test_rejects_scalar_report_path(
    report_paths: object,
) -> None:
    with pytest.raises(
        TypeError,
        match="report_paths must be a sequence",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=report_paths,  # type: ignore[arg-type]
        )


def test_rejects_empty_report_paths() -> None:
    with pytest.raises(
        ValueError,
        match="report_paths must not be empty",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=(),
            report_paths=(),
        )


def test_rejects_non_path_report_member() -> None:
    with pytest.raises(
        TypeError,
        match="only pathlib.Path",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=(object(),),  # type: ignore[arg-type]
        )


def test_rejects_test_and_report_count_mismatch(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "report.xml"
    _write_report(
        report_path,
        _valid_lines(),
    )

    with pytest.raises(
        ValueError,
        match="must have equal lengths",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a", "test-b"),
            report_paths=(report_path,),
        )


def test_rejects_different_executable_line_universes(
    tmp_path: Path,
) -> None:
    first_report = tmp_path / "first.xml"
    second_report = tmp_path / "second.xml"
    _write_report(
        first_report,
        _valid_lines(),
    )
    _write_report(
        second_report,
        _valid_lines()[:-1],
    )

    with pytest.raises(
        ValueError,
        match="identical executable-line entities",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a", "test-b"),
            report_paths=(first_report, second_report),
        )


def test_rejects_non_report_root(tmp_path: Path) -> None:
    report_path = tmp_path / "invalid-root.xml"
    _write_report(
        report_path,
        _valid_lines(),
        root_tag="coverage",
    )

    with pytest.raises(
        ValueError,
        match="root must be 'report'",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=(report_path,),
        )


@pytest.mark.parametrize(
    ("package_name", "source_name", "message"),
    [
        ("", "Alpha.java", "JaCoCo package attribute 'name' must not be empty"),
        (
            "org/example",
            "",
            "sourcefile attribute 'name' must not be empty",
        ),
    ],
)
def test_rejects_empty_required_name(
    tmp_path: Path,
    package_name: str,
    source_name: str,
    message: str,
) -> None:
    report_path = tmp_path / "empty-name.xml"
    _write_report(
        report_path,
        ((package_name, source_name, "10", "0", "1"),),
    )

    with pytest.raises(ValueError, match=message):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=(report_path,),
        )


@pytest.mark.parametrize(
    ("number", "missed", "covered", "message"),
    [
        (None, "0", "1", "missing attribute 'nr'"),
        ("1", None, "1", "missing attribute 'mi'"),
        ("1", "0", None, "missing attribute 'ci'"),
        ("invalid", "0", "1", "attribute 'nr' must be an integer"),
        ("0", "0", "1", "attribute 'nr' must be at least 1"),
        ("1", "-1", "1", "attribute 'mi' must be at least 0"),
        ("1", "0", "-1", "attribute 'ci' must be at least 0"),
    ],
)
def test_rejects_invalid_line_attributes(
    tmp_path: Path,
    number: str | None,
    missed: str | None,
    covered: str | None,
    message: str,
) -> None:
    report_path = tmp_path / "invalid-line.xml"
    _write_report(
        report_path,
        (("org/example", "Alpha.java", number, missed, covered),),
    )

    with pytest.raises(ValueError, match=message):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=(report_path,),
        )


def test_rejects_line_without_executable_instructions(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "no-instructions.xml"
    _write_report(
        report_path,
        (("org/example", "Alpha.java", "10", "0", "0"),),
    )

    with pytest.raises(
        ValueError,
        match="has no executable instructions",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=(report_path,),
        )


def test_rejects_duplicate_line_entity(tmp_path: Path) -> None:
    report_path = tmp_path / "duplicate.xml"
    line = ("org/example", "Alpha.java", "10", "0", "1")
    _write_report(
        report_path,
        (line, line),
        counter_override=(0, 2),
    )

    with pytest.raises(
        ValueError,
        match="duplicate JaCoCo line entity",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=(report_path,),
        )


def test_rejects_report_without_executable_lines(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "no-lines.xml"
    _write_report(
        report_path,
        (),
    )

    with pytest.raises(
        ValueError,
        match="contains no executable production lines",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=(report_path,),
        )


@pytest.mark.parametrize("counter_count", [0, 2])
def test_requires_exactly_one_root_line_counter(
    tmp_path: Path,
    counter_count: int,
) -> None:
    report_path = tmp_path / "counter-count.xml"
    _write_report(
        report_path,
        _valid_lines(),
        counter_count=counter_count,
    )

    with pytest.raises(
        ValueError,
        match="exactly one root LINE counter",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=(report_path,),
        )


def test_rejects_inconsistent_root_line_counter(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "counter-mismatch.xml"
    _write_report(
        report_path,
        _valid_lines(),
        counter_override=(3, 0),
    )

    with pytest.raises(
        ValueError,
        match="does not match source lines",
    ):
        build_jacoco_line_coverage_matrix(
            test_ids=("test-a",),
            report_paths=(report_path,),
        )
