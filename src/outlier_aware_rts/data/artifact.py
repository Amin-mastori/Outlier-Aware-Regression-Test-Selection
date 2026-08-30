"""Reproducible integrity and metadata auditing for ZIP artifacts."""

from __future__ import annotations

import hashlib
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

DEFAULT_AUDIT_CHUNK_SIZE: Final[int] = 16 * 1024 * 1024

ChecksumProgressCallback = Callable[[int, int], None]


@dataclass(frozen=True, slots=True)
class ZipArtifactAudit:
    """Immutable identity and central-directory facts for one ZIP artifact."""

    archive_path: Path
    size_bytes: int
    md5: str
    sha256: str
    zip_members: int
    zip_total_uncompressed_bytes: int
    zip_total_compressed_bytes: int
    readme_member: str
    readme_size_bytes: int
    readme_sha256: str


def audit_zip_artifact(
    archive_path: str | Path,
    *,
    readme_member: str,
    chunk_size: int = DEFAULT_AUDIT_CHUNK_SIZE,
    progress_callback: ChecksumProgressCallback | None = None,
) -> ZipArtifactAudit:
    """Compute immutable ZIP and archived-README facts.

    The archive byte stream is read exactly once while both MD5 and SHA-256
    digests are computed. ZIP-member integrity is intentionally handled by
    :func:`verify_zip_integrity` because it requires a separate decompression
    pass.
    """

    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    normalized_readme_member = readme_member.strip()
    if not normalized_readme_member:
        raise ValueError("readme_member must be non-empty")

    normalized_archive_path = Path(archive_path)
    archive_size = normalized_archive_path.stat().st_size

    md5 = hashlib.md5(usedforsecurity=False)
    sha256 = hashlib.sha256()
    processed = 0

    with normalized_archive_path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            md5.update(chunk)
            sha256.update(chunk)
            processed += len(chunk)

            if progress_callback is not None:
                progress_callback(processed, archive_size)

    with zipfile.ZipFile(normalized_archive_path) as archive:
        members = archive.infolist()

        try:
            readme = archive.read(normalized_readme_member)
        except KeyError as error:
            raise ValueError(
                f"readme member is absent from the ZIP archive: {normalized_readme_member}"
            ) from error

    return ZipArtifactAudit(
        archive_path=normalized_archive_path,
        size_bytes=archive_size,
        md5=md5.hexdigest(),
        sha256=sha256.hexdigest(),
        zip_members=len(members),
        zip_total_uncompressed_bytes=sum(member.file_size for member in members),
        zip_total_compressed_bytes=sum(member.compress_size for member in members),
        readme_member=normalized_readme_member,
        readme_size_bytes=len(readme),
        readme_sha256=hashlib.sha256(readme).hexdigest(),
    )


def verify_zip_integrity(archive_path: str | Path) -> None:
    """Read and CRC-check every ZIP member, raising on the first failure."""

    with zipfile.ZipFile(Path(archive_path)) as archive:
        bad_member = archive.testzip()

    if bad_member is not None:
        raise ValueError(f"ZIP integrity check failed for member: {bad_member}")
