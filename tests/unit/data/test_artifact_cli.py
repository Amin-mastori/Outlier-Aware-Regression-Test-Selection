"""Integration-style tests for the RTPTorrent artifact-audit CLI."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path
from typing import cast

import yaml

from outlier_aware_rts.data import audit_zip_artifact

README_MEMBER = "dataset/readme.md"
README_CONTENT = b"# Synthetic RTPTorrent fixture\n"
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPOSITORY_ROOT / "scripts/audit_rtptorrent_artifact.py"


def _write_archive(path: Path) -> None:
    """Create a minimal valid ZIP artifact."""

    with zipfile.ZipFile(
        path,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        archive.writestr(README_MEMBER, README_CONTENT)
        archive.writestr("dataset/results.csv", "job,test,duration\n1,test-a,0.5\n")


def _create_manifest(archive_path: Path) -> dict[str, object]:
    """Create a manifest containing independently computed fixture facts."""

    audit = audit_zip_artifact(
        archive_path,
        readme_member=README_MEMBER,
        chunk_size=11,
    )

    return {
        "artifact": {
            "filename": archive_path.name,
            "repository_relative_path": str(archive_path),
            "size_bytes": audit.size_bytes,
            "md5": audit.md5,
            "sha256": audit.sha256,
            "zip_members": audit.zip_members,
            "zip_total_uncompressed_bytes": audit.zip_total_uncompressed_bytes,
            "zip_total_compressed_bytes": audit.zip_total_compressed_bytes,
            "zip_integrity": "passed",
        },
        "archived_readme": {
            "member": audit.readme_member,
            "size_bytes": audit.readme_size_bytes,
            "sha256": audit.readme_sha256,
        },
    }


def _write_manifest(
    manifest_path: Path,
    manifest: dict[str, object],
) -> None:
    """Serialize one synthetic manifest."""

    manifest_path.write_text(
        yaml.safe_dump(
            manifest,
            sort_keys=False,
        ),
        encoding="utf-8",
    )


def _run_cli(
    manifest_path: Path,
) -> subprocess.CompletedProcess[str]:
    """Run the real CLI in a subprocess."""

    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--manifest",
            str(manifest_path),
            "--chunk-size",
            "7",
            "--progress-step-bytes",
            "13",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_cli_accepts_exact_artifact_and_manifest(tmp_path: Path) -> None:
    archive_path = tmp_path / "fixture.zip"
    manifest_path = tmp_path / "manifest.yaml"
    _write_archive(archive_path)
    _write_manifest(
        manifest_path,
        _create_manifest(archive_path),
    )

    completed = _run_cli(manifest_path)

    assert completed.returncode == 0
    assert "checksum_scan_started: true" in completed.stdout
    assert "zip_integrity: passed" in completed.stdout
    assert "artifact_manifest_match: true" in completed.stdout
    assert completed.stderr == ""


def test_cli_reports_manifest_mismatch(tmp_path: Path) -> None:
    archive_path = tmp_path / "fixture.zip"
    manifest_path = tmp_path / "manifest.yaml"
    _write_archive(archive_path)
    manifest = _create_manifest(archive_path)
    artifact = cast(dict[str, object], manifest["artifact"])
    artifact["sha256"] = "0" * 64
    _write_manifest(
        manifest_path,
        manifest,
    )

    completed = _run_cli(manifest_path)

    assert completed.returncode == 1
    assert "artifact_manifest_match: false" in completed.stderr
    assert "artifact.sha256" in completed.stderr
    assert "zip_integrity_scan_started" not in completed.stdout
