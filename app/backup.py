from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKUP_PATTERN = re.compile(
    r"^ai_automations-(?P<stamp>[0-9]{8}T[0-9]{6}\.[0-9]{6}Z)-[a-f0-9]{8}\.yaml$"
)


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("xb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o640)
        os.replace(temporary, path)
        fsync_directory(path.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def create_backup(
    backup_dir: Path,
    content: bytes,
    *,
    reason: str,
    operation: str,
    automation_id: str | None,
) -> dict[str, Any]:
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    name = f"ai_automations-{stamp}-{uuid.uuid4().hex[:8]}.yaml"
    path = backup_dir / name
    atomic_write(path, content)
    digest = sha256_bytes(content)
    metadata = {
        "filename": name,
        "timestamp": datetime.now(UTC).isoformat(),
        "hash": digest,
        "size": len(content),
        "reason": reason,
        "operation": operation,
        "automation_id": automation_id,
    }
    meta_path = path.with_suffix(".json")
    atomic_write(
        meta_path,
        (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode(),
    )
    return metadata


def resolve_backup(backup_dir: Path, filename: str) -> Path:
    if not BACKUP_PATTERN.fullmatch(filename):
        raise ValueError("Invalid backup filename")
    candidate = (backup_dir / filename).resolve()
    root = backup_dir.resolve()
    if candidate.parent != root or not candidate.is_file():
        raise ValueError("Backup not found")
    return candidate


def list_backups(backup_dir: Path) -> list[dict[str, Any]]:
    if not backup_dir.exists():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(backup_dir.glob("ai_automations-*.yaml"), reverse=True):
        try:
            if not BACKUP_PATTERN.fullmatch(path.name):
                continue
            content = path.read_bytes()
            meta_path = path.with_suffix(".json")
            metadata = json.loads(meta_path.read_text()) if meta_path.exists() else {}
            records.append(
                {
                    "filename": path.name,
                    "timestamp": metadata.get("timestamp"),
                    "hash": sha256_bytes(content),
                    "size": len(content),
                    "reason": metadata.get("reason"),
                    "operation": metadata.get("operation"),
                    "automation_id": metadata.get("automation_id"),
                }
            )
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return records
