"""Validated contracts for deterministic per-test coverage replay."""

from __future__ import annotations

import csv
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

_MANIFEST_FIELDS = (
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
_JAVA_TEST_NAME = re.compile(
    r"(?:[A-Za-z_$][A-Za-z0-9_$]*\.)+[A-Za-z_$][A-Za-z0-9_$]*",
    flags=re.ASCII,
)
_NON_NEGATIVE_INTEGER = re.compile(r"0|[1-9][0-9]*", flags=re.ASCII)


def _output_slug(test_name: str) -> str:
    """Build a stable readable slug from a fully qualified Java class name."""

    simple_name = test_name.rsplit(".", maxsplit=1)[1].replace("$", "-")
    if simple_name.endswith("Test") and simple_name != "Test":
        simple_name = simple_name[:-4]

    acronym_boundary = re.sub(
        r"([A-Z]+)([A-Z][a-z])",
        r"\1-\2",
        simple_name,
    )
    word_boundary = re.sub(
        r"([a-z0-9])([A-Z])",
        r"\1-\2",
        acronym_boundary,
    )
    return word_boundary.replace("_", "-").lower()


def _required_text(
    row: Mapping[str, str],
    field_name: str,
) -> str:
    """Read one non-empty CSV field without silently trimming it."""

    value = row[field_name]
    if not value:
        raise ValueError(f"{field_name} must not be empty")
    if value != value.strip():
        raise ValueError(f"{field_name} must not contain surrounding whitespace")
    return value


def _non_negative_integer(
    row: Mapping[str, str],
    field_name: str,
) -> int:
    """Parse one canonical non-negative decimal integer."""

    raw_value = _required_text(row, field_name)
    if _NON_NEGATIVE_INTEGER.fullmatch(raw_value) is None:
        raise ValueError(f"{field_name} must be a non-negative integer")
    return int(raw_value)


def _non_negative_float(
    row: Mapping[str, str],
    field_name: str,
) -> float:
    """Parse one finite non-negative floating-point value."""

    raw_value = _required_text(row, field_name)
    try:
        value = float(raw_value)
    except ValueError as error:
        raise ValueError(
            f"{field_name} must be a floating-point number",
        ) from error

    if not math.isfinite(value):
        raise ValueError(f"{field_name} must be finite")
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative")
    return value


def _boolean(
    row: Mapping[str, str],
    field_name: str,
) -> bool:
    """Parse the manifest's canonical title-case boolean representation."""

    raw_value = _required_text(row, field_name)
    if raw_value == "True":
        return True
    if raw_value == "False":
        return False
    raise ValueError(f"{field_name} must be either 'True' or 'False'")


@dataclass(frozen=True, slots=True)
class PerTestCoverageCase:
    """One validated Java test-class replay specification."""

    index: int
    test_name: str
    source_path: PurePosixPath
    recorded_duration_seconds: float
    recorded_test_methods: int
    recorded_failures: int
    recorded_errors: int
    recorded_skipped: int
    recorded_failed: bool

    def __post_init__(self) -> None:
        """Validate cross-field test and source invariants."""

        if self.index < 0:
            raise ValueError("index must be non-negative")

        if _JAVA_TEST_NAME.fullmatch(self.test_name) is None:
            raise ValueError("test_name must be a fully qualified Java class name")

        if self.source_path.is_absolute() or ".." in self.source_path.parts:
            raise ValueError("source_path must be a safe repository-relative path")

        outer_test_name = self.test_name.split("$", maxsplit=1)[0]
        expected_source_path = PurePosixPath(
            "src/test/java",
            f"{outer_test_name.replace('.', '/')}.java",
        )
        if self.source_path != expected_source_path:
            raise ValueError("source_path does not match test_name")

        if not math.isfinite(self.recorded_duration_seconds):
            raise ValueError("recorded_duration_seconds must be finite")
        if self.recorded_duration_seconds < 0:
            raise ValueError("recorded_duration_seconds must be non-negative")

        if self.recorded_test_methods <= 0:
            raise ValueError("recorded_test_methods must be positive")

        outcome_counts = (
            self.recorded_failures,
            self.recorded_errors,
            self.recorded_skipped,
        )
        if any(count < 0 for count in outcome_counts):
            raise ValueError("recorded outcome counts must be non-negative")

        if sum(outcome_counts) > self.recorded_test_methods:
            raise ValueError("recorded outcome counts exceed recorded_test_methods")

        observed_failed = self.recorded_failures > 0 or self.recorded_errors > 0
        if self.recorded_failed != observed_failed:
            raise ValueError("recorded_failed does not match failure and error counts")

    @property
    def output_key(self) -> str:
        """Return the deterministic directory key for this replay."""

        return f"{self.index:03d}-{_output_slug(self.test_name)}"


@dataclass(frozen=True, slots=True)
class PerTestCoverageManifest:
    """An ordered, gap-free collection of per-test replay cases."""

    cases: tuple[PerTestCoverageCase, ...]

    def __init__(
        self,
        cases: Sequence[PerTestCoverageCase],
    ) -> None:
        """Validate manifest ordering and identifier uniqueness."""

        normalized_cases = tuple(cases)
        if not normalized_cases:
            raise ValueError("per-test coverage manifest must not be empty")

        expected_indices = tuple(range(len(normalized_cases)))
        observed_indices = tuple(case.index for case in normalized_cases)
        if observed_indices != expected_indices:
            raise ValueError("manifest indices must be ordered and contiguous from zero")

        test_names = tuple(case.test_name for case in normalized_cases)
        if len(test_names) != len(set(test_names)):
            raise ValueError("manifest test_name values must be unique")

        object.__setattr__(self, "cases", normalized_cases)

    @property
    def n_cases(self) -> int:
        """Return the number of ordered test-class replays."""

        return len(self.cases)

    @property
    def test_ids(self) -> tuple[str, ...]:
        """Return test identifiers in canonical manifest order."""

        return tuple(case.test_name for case in self.cases)


def _parse_case(row: Mapping[str, str]) -> PerTestCoverageCase:
    """Parse one validated manifest row."""

    test_name = _required_text(row, "test_name")
    source_path = PurePosixPath(_required_text(row, "source_path"))
    return PerTestCoverageCase(
        index=_non_negative_integer(row, "index"),
        test_name=test_name,
        source_path=source_path,
        recorded_duration_seconds=_non_negative_float(
            row,
            "recorded_duration_seconds",
        ),
        recorded_test_methods=_non_negative_integer(
            row,
            "recorded_test_methods",
        ),
        recorded_failures=_non_negative_integer(row, "recorded_failures"),
        recorded_errors=_non_negative_integer(row, "recorded_errors"),
        recorded_skipped=_non_negative_integer(row, "recorded_skipped"),
        recorded_failed=_boolean(row, "recorded_failed"),
    )


def write_per_test_coverage_manifest(
    manifest: PerTestCoverageManifest,
    manifest_path: Path,
) -> None:
    """Write a validated manifest to a new UTF-8 CSV using the loader schema."""
    with manifest_path.open("x", encoding="utf-8", newline="") as manifest_file:
        writer = csv.DictWriter(manifest_file, fieldnames=_MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(asdict(case) for case in manifest.cases)


def load_per_test_coverage_manifest(
    manifest_path: Path,
) -> PerTestCoverageManifest:
    """Load an exact-schema UTF-8 CSV replay manifest."""

    with manifest_path.open(
        encoding="utf-8",
        newline="",
    ) as manifest_file:
        reader = csv.DictReader(manifest_file)
        if reader.fieldnames != list(_MANIFEST_FIELDS):
            raise ValueError("per-test coverage manifest has an unexpected CSV header")

        cases: list[PerTestCoverageCase] = []
        for row_number, raw_row in enumerate(reader, start=2):
            if None in raw_row:
                raise ValueError(f"manifest row {row_number} contains extra CSV fields")

            row: dict[str, str] = {}
            for field_name in _MANIFEST_FIELDS:
                value = raw_row.get(field_name)
                if value is None:
                    raise ValueError(
                        f"manifest row {row_number} is missing field {field_name!r}",
                    )
                row[field_name] = value

            try:
                cases.append(_parse_case(row))
            except ValueError as error:
                raise ValueError(
                    f"invalid manifest row {row_number}: {error}",
                ) from error

    return PerTestCoverageManifest(cases)
