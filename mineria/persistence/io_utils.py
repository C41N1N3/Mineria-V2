"""
Mineria Atomic Save I/O, Backup Rotation & SHA-256 Integrity Envelopes
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (SAVE-006, SAVE-007, SAVE-008)

Pure-Python crash-safe file persistence using sibling temp files, fsync,
atomic os.replace, rolling .bak backups, and SHA-256 checksum verification.
"""

import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, Mapping, Optional


class SaveCorruptionError(Exception):
    """Raised when a save file fails JSON parsing, framing, schema, or SHA-256 checks."""


def compute_sha256(data: bytes) -> str:
    """Returns lowercase hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def backup_path_for(target_path: Path) -> Path:
    """Returns the canonical sibling backup path (<name>.bak) for target_path."""
    return target_path.with_name(target_path.name + ".bak")


def _atomic_write_raw(target_path: Path, data: bytes) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(target_path.parent),
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(tmp_path), str(target_path))
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def atomic_write_bytes(target_path: Path, data: bytes, *, backup: bool = True) -> None:
    """
    Atomically writes `data` to `target_path`.
    When `backup=True` and `target_path` already exists, its previous bytes are
    atomically preserved in `<target_path>.bak` before replacing the primary file.
    """
    if backup and target_path.exists():
        try:
            prev_bytes = target_path.read_bytes()
            _atomic_write_raw(backup_path_for(target_path), prev_bytes)
        except OSError:
            pass
    _atomic_write_raw(target_path, data)


def _canonical_json_bytes(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def write_envelope_json(
    target_path: Path,
    payload: Mapping[str, Any],
    *,
    schema_version: int,
    backup: bool = True,
) -> str:
    """
    Wraps `payload` in a SHA-256 integrity envelope and writes it atomically.
    Returns the computed SHA-256 hex digest.
    """
    digest = compute_sha256(_canonical_json_bytes(payload))
    envelope = {
        "schema_version": int(schema_version),
        "sha256": digest,
        "payload": payload,
    }
    raw = json.dumps(envelope, sort_keys=True, indent=2, ensure_ascii=False).encode("utf-8")
    atomic_write_bytes(target_path, raw, backup=backup)
    return digest


def _parse_and_verify_envelope(
    path: Path,
    *,
    expected_schema_version: Optional[int],
) -> Dict[str, Any]:
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SaveCorruptionError(f"Failed to read or parse {path.name}: {exc}") from exc

    if not isinstance(data, dict):
        raise SaveCorruptionError(f"Envelope root in {path.name} must be a JSON object")

    if "schema_version" not in data or "sha256" not in data or "payload" not in data:
        raise SaveCorruptionError(f"Envelope in {path.name} is missing required integrity fields")

    version = data["schema_version"]
    if not isinstance(version, int) or isinstance(version, bool):
        raise SaveCorruptionError(f"Invalid schema_version in {path.name}: {version!r}")
    if expected_schema_version is not None and version != expected_schema_version:
        raise SaveCorruptionError(
            f"Unsupported schema_version in {path.name}: expected {expected_schema_version}, got {version}"
        )

    payload = data["payload"]
    if not isinstance(payload, dict):
        raise SaveCorruptionError(f"Envelope payload in {path.name} must be a JSON object")

    actual_digest = compute_sha256(_canonical_json_bytes(payload))
    expected_digest = data["sha256"]
    if not isinstance(expected_digest, str) or actual_digest != expected_digest:
        raise SaveCorruptionError(
            f"SHA-256 checksum mismatch in {path.name}: expected {expected_digest!r}, got {actual_digest!r}"
        )

    return payload


def read_envelope_json(
    target_path: Path,
    *,
    expected_schema_version: Optional[int] = None,
    fallback_to_backup: bool = True,
) -> Dict[str, Any]:
    """
    Reads and verifies a SHA-256 JSON envelope from `target_path`.
    If the primary file is corrupt and `fallback_to_backup=True`, attempts verified
    recovery from `<target_path>.bak`. Raises SaveCorruptionError if unrecoverable.
    """
    primary_error: Optional[SaveCorruptionError] = None
    if target_path.exists():
        try:
            return _parse_and_verify_envelope(
                target_path, expected_schema_version=expected_schema_version
            )
        except SaveCorruptionError as exc:
            primary_error = exc
    else:
        primary_error = SaveCorruptionError(f"Save file not found: {target_path}")

    bak_path = backup_path_for(target_path)
    if fallback_to_backup and bak_path.exists():
        try:
            return _parse_and_verify_envelope(
                bak_path, expected_schema_version=expected_schema_version
            )
        except SaveCorruptionError as bak_exc:
            raise SaveCorruptionError(
                f"Both primary ({primary_error}) and backup ({bak_exc}) failed verification"
            ) from bak_exc

    raise primary_error