"""Verify the local RTPTorrent ZIP artifact against its audit manifest."""

from __future__ import annotations

import argparse
import sys
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast

import yaml

from outlier_aware_rts.data import (
    DEFAULT_AUDIT_CHUNK_SIZE,
    ZipArtifactAudit,
    audit_zip_artifact,
    verify_zip_integrity,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST_PATH = Path("configs/datasets/rtptorrent_littleproxy.yaml")
DEFAULT_PROGRESS_STEP_BYTES = 512 * 1024 * 1024


class _ProgressReporter:
    """Throttle checksum progress output to a fixed byte interval."""

    def __init__(self, progress_step_bytes: int) -> None:
        self._progress_step_bytes = progress_step_bytes
        self._next_progress = progress_step_bytes

    def __call__(self, processed: int, total: int) -> None:
        if processed < self._next_progress and processed != total:
            return

        percentage = processed * 100 / total
        print(
            "checksum_progress_bytes:",
            processed,
            "| percentage:",
            round(percentage, 2),
            flush=True,
        )

        while self._next_progress <= processed:
            self._next_progress += self._progress_step_bytes


def _positive_integer(value: str) -> int:
    """Parse one strictly positive command-line integer."""

    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be a positive integer")
    return parsed


def _resolve_repository_path(path: Path) -> Path:
    """Resolve relative CLI and manifest paths from the repository root."""

    if path.is_absolute():
        return path
    return REPOSITORY_ROOT / path


def _require_mapping(
    value: object,
    *,
    field_name: str,
) -> Mapping[str, object]:
    """Require a manifest value to be a mapping."""

    if not isinstance(value, Mapping):
        raise ValueError(f"{field_name} must be a mapping")
    return cast(Mapping[str, object], value)


def _require_value(
    section: Mapping[str, object],
    key: str,
    *,
    section_name: str,
) -> object:
    """Read one required manifest field."""

    if key not in section:
        raise ValueError(f"missing manifest field: {section_name}.{key}")
    return section[key]


def _require_string(
    section: Mapping[str, object],
    key: str,
    *,
    section_name: str,
) -> str:
    """Read one required non-empty manifest string."""

    value = _require_value(
        section,
        key,
        section_name=section_name,
    )
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{section_name}.{key} must be a non-empty string")
    return value.strip()


def _load_manifest_sections(
    manifest_path: Path,
) -> tuple[Mapping[str, object], Mapping[str, object]]:
    """Load the two manifest sections used for immutable artifact checks."""

    loaded: object = yaml.safe_load(
        manifest_path.read_text(encoding="utf-8"),
    )
    manifest = _require_mapping(
        loaded,
        field_name="manifest root",
    )
    artifact = _require_mapping(
        _require_value(
            manifest,
            "artifact",
            section_name="manifest",
        ),
        field_name="artifact",
    )
    archived_readme = _require_mapping(
        _require_value(
            manifest,
            "archived_readme",
            section_name="manifest",
        ),
        field_name="archived_readme",
    )
    return artifact, archived_readme


def _expected_values(
    artifact: Mapping[str, object],
    archived_readme: Mapping[str, object],
) -> dict[str, object]:
    """Extract exact expected facts from the manifest."""

    return {
        "artifact.filename": _require_value(
            artifact,
            "filename",
            section_name="artifact",
        ),
        "artifact.size_bytes": _require_value(
            artifact,
            "size_bytes",
            section_name="artifact",
        ),
        "artifact.md5": _require_value(
            artifact,
            "md5",
            section_name="artifact",
        ),
        "artifact.sha256": _require_value(
            artifact,
            "sha256",
            section_name="artifact",
        ),
        "artifact.zip_members": _require_value(
            artifact,
            "zip_members",
            section_name="artifact",
        ),
        "artifact.zip_total_uncompressed_bytes": _require_value(
            artifact,
            "zip_total_uncompressed_bytes",
            section_name="artifact",
        ),
        "artifact.zip_total_compressed_bytes": _require_value(
            artifact,
            "zip_total_compressed_bytes",
            section_name="artifact",
        ),
        "archived_readme.member": _require_value(
            archived_readme,
            "member",
            section_name="archived_readme",
        ),
        "archived_readme.size_bytes": _require_value(
            archived_readme,
            "size_bytes",
            section_name="archived_readme",
        ),
        "archived_readme.sha256": _require_value(
            archived_readme,
            "sha256",
            section_name="archived_readme",
        ),
    }


def _observed_values(audit: ZipArtifactAudit) -> dict[str, object]:
    """Convert an artifact audit into manifest-addressable values."""

    return {
        "artifact.filename": audit.archive_path.name,
        "artifact.size_bytes": audit.size_bytes,
        "artifact.md5": audit.md5,
        "artifact.sha256": audit.sha256,
        "artifact.zip_members": audit.zip_members,
        "artifact.zip_total_uncompressed_bytes": audit.zip_total_uncompressed_bytes,
        "artifact.zip_total_compressed_bytes": audit.zip_total_compressed_bytes,
        "archived_readme.member": audit.readme_member,
        "archived_readme.size_bytes": audit.readme_size_bytes,
        "archived_readme.sha256": audit.readme_sha256,
    }


def _find_mismatches(
    expected: Mapping[str, object],
    observed: Mapping[str, object],
) -> tuple[str, ...]:
    """Return deterministic diagnostics for every differing value."""

    return tuple(
        f"{field}: expected {expected_value!r}, observed {observed[field]!r}"
        for field, expected_value in expected.items()
        if expected_value != observed[field]
    )


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse command-line arguments."""

    parser = argparse.ArgumentParser(
        description="Verify RTPTorrent artifact identity and ZIP integrity.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST_PATH,
        help="Manifest path, relative to the repository root unless absolute.",
    )
    parser.add_argument(
        "--archive",
        type=Path,
        help="Override the archive path recorded in the manifest.",
    )
    parser.add_argument(
        "--chunk-size",
        type=_positive_integer,
        default=DEFAULT_AUDIT_CHUNK_SIZE,
        help="Checksum read size in bytes.",
    )
    parser.add_argument(
        "--progress-step-bytes",
        type=_positive_integer,
        default=DEFAULT_PROGRESS_STEP_BYTES,
        help="Minimum number of newly processed bytes between progress messages.",
    )
    parser.add_argument(
        "--skip-integrity-check",
        action="store_true",
        help="Skip the separate full ZIP-member CRC scan.",
    )
    return parser.parse_args(argv)


def _run(arguments: argparse.Namespace) -> int:
    """Execute manifest comparison and optional full ZIP integrity checking."""

    manifest_path = _resolve_repository_path(cast(Path, arguments.manifest))
    artifact, archived_readme = _load_manifest_sections(manifest_path)

    archive_override = cast(Path | None, arguments.archive)
    if archive_override is None:
        recorded_path = _require_string(
            artifact,
            "repository_relative_path",
            section_name="artifact",
        )
        archive_path = _resolve_repository_path(Path(recorded_path))
    else:
        archive_path = _resolve_repository_path(archive_override)

    readme_member = _require_string(
        archived_readme,
        "member",
        section_name="archived_readme",
    )
    reporter = _ProgressReporter(
        cast(int, arguments.progress_step_bytes),
    )

    print("manifest:", manifest_path)
    print("archive:", archive_path)
    print("checksum_scan_started: true", flush=True)

    audit = audit_zip_artifact(
        archive_path,
        readme_member=readme_member,
        chunk_size=cast(int, arguments.chunk_size),
        progress_callback=reporter,
    )

    expected = _expected_values(
        artifact,
        archived_readme,
    )
    observed = _observed_values(audit)
    mismatches = _find_mismatches(expected, observed)

    print("md5:", audit.md5)
    print("sha256:", audit.sha256)
    print("zip_members:", audit.zip_members)
    print("zip_total_uncompressed_bytes:", audit.zip_total_uncompressed_bytes)
    print("zip_total_compressed_bytes:", audit.zip_total_compressed_bytes)
    print("readme_member:", audit.readme_member)
    print("readme_bytes:", audit.readme_size_bytes)
    print("readme_sha256:", audit.readme_sha256)

    if mismatches:
        print("artifact_manifest_match: false", file=sys.stderr)
        for mismatch in mismatches:
            print(" -", mismatch, file=sys.stderr)
        return 1

    expected_integrity = _require_value(
        artifact,
        "zip_integrity",
        section_name="artifact",
    )
    if expected_integrity != "passed":
        raise ValueError("artifact.zip_integrity must be 'passed'")

    if cast(bool, arguments.skip_integrity_check):
        print("zip_integrity: skipped")
    else:
        print("zip_integrity_scan_started: true", flush=True)
        verify_zip_integrity(archive_path)
        print("zip_integrity: passed")

    print("artifact_manifest_match: true")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI with concise operational error reporting."""

    arguments = _parse_arguments(argv)

    try:
        return _run(arguments)
    except (OSError, ValueError, zipfile.BadZipFile, yaml.YAMLError) as error:
        print(f"artifact_audit_error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
