from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest
from conftest import FakeHA

from app.automations import SecretRedactingFilter
from app.validation import ValidationError, load_yaml_list


@pytest.mark.asyncio
async def test_valid_automation_creation_defaults_disabled(manager, candidate):
    result = await manager.create(candidate)
    assert result["success"] is True
    entries = load_yaml_list(manager.path.read_text())
    assert len(entries) == 1
    assert entries[0]["id"].startswith("ai_")
    assert entries[0]["initial_state"] is False
    assert manager.backups()


@pytest.mark.asyncio
async def test_duplicate_ids_are_rejected(manager, candidate):
    candidate["id"] = "ai_duplicate"
    assert (await manager.create(candidate))["success"] is True
    with pytest.raises(ValidationError, match="Duplicate"):
        await manager.create(candidate)


@pytest.mark.asyncio
async def test_update_and_delete(manager, candidate):
    candidate["id"] = "ai_change_me"
    assert (await manager.create(candidate))["success"] is True
    updated = await manager.update("ai_change_me", patch={"description": "updated safely"})
    assert updated["success"] is True
    assert manager.get("ai_change_me")["description"] == "updated safely"
    deleted = await manager.delete("ai_change_me")
    assert deleted["success"] is True
    assert deleted["entity_registry_cleanup"]["removed"] is True
    assert load_yaml_list(manager.path.read_text()) == []


@pytest.mark.asyncio
async def test_failed_ha_validation_restores_exact_file(tmp_path, candidate):
    automation_file = tmp_path / "ai_automations.yaml"
    original = b"[]\n"
    automation_file.write_bytes(original)
    logger = logging.getLogger("test.failed_validation")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    from app.automations import AutomationManager

    manager = AutomationManager(automation_file, tmp_path / "backups", FakeHA(valid=False), logger)
    result = await manager.create(candidate)
    assert result["success"] is False
    assert result["rolled_back"] is True
    assert result["restoration_verified"] is True
    assert automation_file.read_bytes() == original
    assert manager.ha.reload_count == 0


@pytest.mark.asyncio
async def test_atomic_write_failure_leaves_original(manager, candidate, monkeypatch):
    original = manager.path.read_bytes()

    def fail_atomic_write(path, content):
        raise OSError("deliberate atomic write failure")

    monkeypatch.setattr("app.automations.atomic_write", fail_atomic_write)
    with pytest.raises(OSError, match="deliberate"):
        await manager.create(candidate)
    assert manager.path.read_bytes() == original


@pytest.mark.asyncio
async def test_backup_restoration(manager, candidate):
    candidate["id"] = "ai_restore_test"
    created = await manager.create(candidate)
    empty_backup = created["backup"]["filename"]
    result = await manager.rollback(empty_backup)
    assert result["success"] is True
    assert result["restored_backup"] == empty_backup
    assert load_yaml_list(manager.path.read_text()) == []


@pytest.mark.asyncio
async def test_concurrent_writes_are_serialized(manager, candidate):
    first = dict(candidate, id="ai_concurrent_one", alias="Concurrent one")
    second = dict(candidate, id="ai_concurrent_two", alias="Concurrent two")
    results = await asyncio.gather(manager.create(first), manager.create(second))
    assert all(result["success"] for result in results)
    entries = load_yaml_list(manager.path.read_text())
    assert {entry["id"] for entry in entries} == {
        "ai_concurrent_one",
        "ai_concurrent_two",
    }


def test_token_redaction_from_logs(tmp_path: Path):
    token = "secret-token-that-must-never-appear"
    path = tmp_path / "audit.log"
    handler = logging.FileHandler(path)
    handler.addFilter(SecretRedactingFilter([token]))
    logger = logging.getLogger("test.redaction")
    logger.handlers.clear()
    logger.propagate = False
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.info("request token=%s", token)
    handler.flush()
    content = path.read_text()
    assert token not in content
    assert "[REDACTED]" in content


def test_audit_records_have_timestamp(manager, tmp_path: Path):
    path = tmp_path / "timestamp.log"
    handler = logging.FileHandler(path)
    logger = manager.logger
    logger.handlers.clear()
    logger.propagate = False
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    manager._audit(operation="test", success=True)
    handler.flush()
    record = __import__("json").loads(path.read_text())
    assert record["timestamp"].endswith("+00:00")


@pytest.mark.asyncio
async def test_runtime_mutations_are_audited(manager, candidate, tmp_path: Path):
    path = tmp_path / "runtime.log"
    handler = logging.FileHandler(path)
    logger = manager.logger
    logger.handlers.clear()
    logger.propagate = False
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    candidate["id"] = "ai_runtime_audit"
    await manager.create(candidate)
    await manager.enable("ai_runtime_audit")
    await manager.trigger("ai_runtime_audit")
    await manager.disable("ai_runtime_audit")
    handler.flush()
    records = [
        __import__("json").loads(line) for line in path.read_text().splitlines() if line.strip()
    ]
    operations = {record["operation"] for record in records}
    assert {"enable", "trigger", "disable"} <= operations
    assert all(record.get("timestamp") for record in records)
