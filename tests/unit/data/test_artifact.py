"""Unit tests for reproducible ZIP artifact auditing."""

from __future__ import annotations

import hashlib
import zipfile
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from outlier_aware_rts.data import (
    ZipArtifactAudit,
    audit_zip_artifact,
    verify_zip_integrity,
)

README_MEMBER = "dataset/readme.md"
README_CONTENT = b"# Synthetic dataset\n"
PAYLOAD_CONTENT = b"synthetic-payload" * 8


def _write_valid_archive(path: Path) -> None:
    """Create a small deterministic-schema ZIP fixture."""

    with zipfile.ZipFile(
        path,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        archive.writestr(README_MEMBER, README_CONTENT)
        archive.writestr("dataset/payload.bin", PAYLOAD_CONTENT)


def _audit(path: Path) -> ZipArtifactAudit:
    """Audit a valid fixture without a progress callback."""

    return audit_zip_artifact(
        path,
        readme_member=README_MEMBER,
        chunk_size=7,
    )


def test_audits_archive_identity_structure_and_readme(tmp_path: Path) -> None:
    archive_path = tmp_path / "artifact.zip"
    _write_valid_archive(archive_path)
    progress_updates: list[tuple[int, int]] = []

    def record_progress(processed: int, total: int) -> None:
        progress_updates.append((processed, total))

    result = audit_zip_artifact(
        archive_path,
        readme_member=f"  {README_MEMBER}  ",
        chunk_size=7,
        progress_callback=record_progress,
    )

    archive_bytes = archive_path.read_bytes()
    with zipfile.ZipFile(archive_path) as archive:
        members = archive.infolist()

    assert result.archive_path == archive_path
    assert result.size_bytes == len(archive_bytes)
    assert (
        result.md5
        == hashlib.md5(
            archive_bytes,
            usedforsecurity=False,
        ).hexdigest()
    )
    assert result.sha256 == hashlib.sha256(archive_bytes).hexdigest()
    assert result.zip_members == 2
    assert result.zip_total_uncompressed_bytes == sum(member.file_size for member in members)
    assert result.zip_total_compressed_bytes == sum(member.compress_size for member in members)
    assert result.readme_member == README_MEMBER
    assert result.readme_size_bytes == len(README_CONTENT)
    assert result.readme_sha256 == hashlib.sha256(README_CONTENT).hexdigest()
    assert progress_updates
    assert progress_updates[-1] == (len(archive_bytes), len(archive_bytes))


@pytest.mark.parametrize("chunk_size", [0, -1])
def test_rejects_non_positive_chunk_size(
    tmp_path: Path,
    chunk_size: int,
) -> None:
    archive_path = tmp_path / "artifact.zip"
    _write_valid_archive(archive_path)

    with pytest.raises(ValueError, match="chunk_size must be positive"):
        audit_zip_artifact(
            archive_path,
            readme_member=README_MEMBER,
            chunk_size=chunk_size,
        )


def test_rejects_empty_readme_member(tmp_path: Path) -> None:
    archive_path = tmp_path / "artifact.zip"
    _write_valid_archive(archive_path)

    with pytest.raises(ValueError, match="readme_member must be non-empty"):
        audit_zip_artifact(
            archive_path,
            readme_member="   ",
        )


def test_rejects_missing_readme_member(tmp_path: Path) -> None:
    archive_path = tmp_path / "artifact.zip"
    _write_valid_archive(archive_path)

    with pytest.raises(ValueError, match="readme member is absent"):
        audit_zip_artifact(
            archive_path,
            readme_member="dataset/missing.md",
        )


def test_result_is_immutable(tmp_path: Path) -> None:
    archive_path = tmp_path / "artifact.zip"
    _write_valid_archive(archive_path)
    result = _audit(archive_path)
    attribute_name = "size_bytes"

    with pytest.raises(FrozenInstanceError):
        setattr(result, attribute_name, 0)


def test_integrity_check_accepts_valid_archive(tmp_path: Path) -> None:
    archive_path = tmp_path / "artifact.zip"
    _write_valid_archive(archive_path)

    verify_zip_integrity(archive_path)


def test_integrity_check_reports_first_bad_member(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archive_path = tmp_path / "artifact.zip"
    _write_valid_archive(archive_path)

    def report_bad_member(_: zipfile.ZipFile) -> str:
        return "dataset/payload.bin"

    monkeypatch.setattr(
        zipfile.ZipFile,
        "testzip",
        report_bad_member,
    )

    with pytest.raises(ValueError, match="dataset/payload.bin"):
        verify_zip_integrity(archive_path)
