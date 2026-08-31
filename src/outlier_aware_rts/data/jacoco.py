"""Build validated line-level coverage matrices from JaCoCo XML reports."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix

from outlier_aware_rts.data.coverage import CoverageMatrix


@dataclass(frozen=True, slots=True)
class _LineCoverage:
    """One parsed report with a stable executable-line universe."""

    entity_ids: tuple[str, ...]
    covered_entity_ids: frozenset[str]


def _required_attribute(
    attributes: Mapping[str, str],
    name: str,
    *,
    context: str,
) -> str:
    """Read one required non-empty XML attribute."""

    value = attributes.get(name)
    if value is None:
        raise ValueError(f"{context} is missing attribute {name!r}")

    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{context} attribute {name!r} must not be empty")

    return normalized


def _integer_attribute(
    attributes: Mapping[str, str],
    name: str,
    *,
    context: str,
    minimum: int,
) -> int:
    """Read one bounded integer XML attribute."""

    raw_value = _required_attribute(
        attributes,
        name,
        context=context,
    )

    try:
        value = int(raw_value)
    except ValueError as error:
        raise ValueError(
            f"{context} attribute {name!r} must be an integer",
        ) from error

    if value < minimum:
        raise ValueError(
            f"{context} attribute {name!r} must be at least {minimum}",
        )

    return value


def _read_jacoco_line_coverage(report_path: Path) -> _LineCoverage:
    """Parse executable and covered production lines from one report."""

    root = ET.parse(report_path).getroot()
    if root.tag != "report":
        raise ValueError("JaCoCo XML root must be 'report'")

    coverage_by_entity: dict[str, bool] = {}

    for package in root.findall("package"):
        package_name = _required_attribute(
            package.attrib,
            "name",
            context="JaCoCo package",
        )

        for source_file in package.findall("sourcefile"):
            source_name = _required_attribute(
                source_file.attrib,
                "name",
                context=f"JaCoCo package {package_name!r} sourcefile",
            )

            for line in source_file.findall("line"):
                context = f"JaCoCo line in {package_name}/{source_name}"
                line_number = _integer_attribute(
                    line.attrib,
                    "nr",
                    context=context,
                    minimum=1,
                )
                missed_instructions = _integer_attribute(
                    line.attrib,
                    "mi",
                    context=context,
                    minimum=0,
                )
                covered_instructions = _integer_attribute(
                    line.attrib,
                    "ci",
                    context=context,
                    minimum=0,
                )

                if missed_instructions + covered_instructions == 0:
                    raise ValueError(
                        f"{context} {line_number} has no executable instructions",
                    )

                entity_id = f"{package_name}/{source_name}:{line_number}"
                if entity_id in coverage_by_entity:
                    raise ValueError(
                        f"duplicate JaCoCo line entity: {entity_id}",
                    )

                coverage_by_entity[entity_id] = covered_instructions > 0

    if not coverage_by_entity:
        raise ValueError("JaCoCo report contains no executable production lines")

    line_counters = [
        counter for counter in root.findall("counter") if counter.attrib.get("type") == "LINE"
    ]
    if len(line_counters) != 1:
        raise ValueError("JaCoCo report must contain exactly one root LINE counter")

    line_counter = line_counters[0]
    reported_missed = _integer_attribute(
        line_counter.attrib,
        "missed",
        context="JaCoCo root LINE counter",
        minimum=0,
    )
    reported_covered = _integer_attribute(
        line_counter.attrib,
        "covered",
        context="JaCoCo root LINE counter",
        minimum=0,
    )
    observed_covered = sum(coverage_by_entity.values())
    observed_missed = len(coverage_by_entity) - observed_covered

    if (reported_missed, reported_covered) != (
        observed_missed,
        observed_covered,
    ):
        raise ValueError("JaCoCo root LINE counter does not match source lines")

    entity_ids = tuple(sorted(coverage_by_entity))
    covered_entity_ids = frozenset(
        entity_id for entity_id in entity_ids if coverage_by_entity[entity_id]
    )
    return _LineCoverage(
        entity_ids=entity_ids,
        covered_entity_ids=covered_entity_ids,
    )


def build_jacoco_line_coverage_matrix(
    *,
    test_ids: Sequence[str],
    report_paths: Sequence[Path],
) -> CoverageMatrix:
    """Convert ordered per-test JaCoCo reports into binary line coverage."""

    if isinstance(report_paths, (str, bytes, Path)):
        raise TypeError("report_paths must be a sequence of pathlib.Path values")

    normalized_paths = tuple(report_paths)
    if not normalized_paths:
        raise ValueError("report_paths must not be empty")

    if not all(isinstance(path, Path) for path in normalized_paths):
        raise TypeError("report_paths must contain only pathlib.Path values")

    if len(test_ids) != len(normalized_paths):
        raise ValueError("test_ids and report_paths must have equal lengths")

    parsed_reports = tuple(
        _read_jacoco_line_coverage(report_path) for report_path in normalized_paths
    )
    entity_ids = parsed_reports[0].entity_ids

    for report in parsed_reports[1:]:
        if report.entity_ids != entity_ids:
            raise ValueError(
                "JaCoCo reports must describe identical executable-line entities",
            )

    entity_index = {entity_id: column_index for column_index, entity_id in enumerate(entity_ids)}
    row_indices: list[int] = []
    column_indices: list[int] = []

    for row_index, report in enumerate(parsed_reports):
        for entity_id in report.covered_entity_ids:
            row_indices.append(row_index)
            column_indices.append(entity_index[entity_id])

    matrix = csr_matrix(
        (
            np.ones(len(row_indices), dtype=np.bool_),
            (row_indices, column_indices),
        ),
        shape=(len(parsed_reports), len(entity_ids)),
    )
    return CoverageMatrix(
        test_ids=test_ids,
        entity_ids=entity_ids,
        matrix=matrix,
    )
