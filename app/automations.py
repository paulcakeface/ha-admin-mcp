from __future__ import annotations

import asyncio
import difflib
import json
import logging
from collections.abc import Callable
from copy import deepcopy
from datetime import UTC
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from filelock import FileLock

from app.backup import (
    atomic_write,
    create_backup,
    list_backups,
    resolve_backup,
    sha256_bytes,
)
from app.homeassistant import HAAPIError, HomeAssistantClient
from app.validation import (
    ValidationError,
    dump_yaml_list,
    ensure_id,
    load_yaml_list,
    parse_candidate,
    summarize_section,
    validate_automation,
    validate_collection,
)

AutomationList = list[dict[str, Any]]


class SecretRedactingFilter(logging.Filter):
    def __init__(self, secrets: list[str]) -> None:
        super().__init__()
        self.secrets = [secret for secret in secrets if secret]

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for secret in self.secrets:
            message = message.replace(secret, "[REDACTED]")
        record.msg = message
        record.args = ()
        return True


def configure_audit_logger(
    log_dir: Path, level: str, secrets: list[str] | None = None
) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ha_admin_mcp.audit")
    logger.setLevel(getattr(logging, level, logging.INFO))
    logger.propagate = False
    if not logger.handlers:
        handler = RotatingFileHandler(
            log_dir / "mutations.jsonl",
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler.addFilter(SecretRedactingFilter(secrets or []))
        logger.addHandler(handler)
    return logger


class AutomationManager:
    def __init__(
        self,
        automations_file: Path,
        backup_dir: Path,
        ha: HomeAssistantClient,
        logger: logging.Logger,
    ) -> None:
        self.path = automations_file
        self.backup_dir = backup_dir
        self.ha = ha
        self.logger = logger
        self.lock = FileLock(str(self.path) + ".lock")
        self.async_lock = asyncio.Lock()

    def _read_bytes(self) -> bytes:
        if not self.path.exists():
            raise ValidationError(f"AI automation file does not exist: {self.path}")
        return self.path.read_bytes()

    def _read(self) -> list[dict[str, Any]]:
        return load_yaml_list(self._read_bytes().decode("utf-8"))

    @staticmethod
    def _diff(before: bytes, after: bytes, before_name: str, after_name: str) -> str:
        return "".join(
            difflib.unified_diff(
                before.decode("utf-8").splitlines(keepends=True),
                after.decode("utf-8").splitlines(keepends=True),
                fromfile=before_name,
                tofile=after_name,
            )
        )

    def _audit(self, **fields: Any) -> None:
        from datetime import datetime

        fields.setdefault("timestamp", datetime.now(UTC).isoformat())
        self.logger.info(json.dumps(fields, sort_keys=True, default=str))

    async def _runtime_mutation(
        self,
        operation: str,
        automation_id: str | None,
        callback: Callable[[], Any],
    ) -> dict[str, Any]:
        digest = sha256_bytes(self._read_bytes())
        try:
            result = await callback()
        except Exception as exc:
            self._audit(
                operation=operation,
                automation_id=automation_id,
                success=False,
                before_hash=digest,
                after_hash=digest,
                validation="not_applicable",
                backup=None,
                error=str(exc),
            )
            raise
        self._audit(
            operation=operation,
            automation_id=automation_id,
            success=True,
            before_hash=digest,
            after_hash=digest,
            validation="not_applicable",
            backup=None,
        )
        return result

    async def health(self) -> dict[str, Any]:
        try:
            items = self._read()
            file_status = {
                "exists": True,
                "valid": True,
                "path": str(self.path),
                "sha256": sha256_bytes(self._read_bytes()),
            }
            count = len(items)
        except (OSError, UnicodeDecodeError, ValidationError) as exc:
            file_status = {
                "exists": self.path.exists(),
                "valid": False,
                "path": str(self.path),
                "error": str(exc),
            }
            count = None
        ha_health = await self.ha.health()
        from datetime import datetime

        return {
            "mcp": "healthy",
            "home_assistant": ha_health,
            "ai_automation_file": file_status,
            "ai_automation_count": count,
            "timestamp": datetime.now(UTC).isoformat(),
        }

    async def list(self) -> list[dict[str, Any]]:
        items = self._read()
        states_by_id: dict[str, dict[str, Any]] = {}
        if self.ha.configured:
            try:
                states_by_id = {
                    str((state.get("attributes") or {}).get("id")): state
                    for state in await self.ha.automation_states()
                    if (state.get("attributes") or {}).get("id") is not None
                }
            except HAAPIError:
                states_by_id = {}
        result: list[dict[str, Any]] = []
        for item in items:
            automation_id = str(item["id"])
            state = states_by_id.get(automation_id)
            attributes = (state or {}).get("attributes") or {}
            result.append(
                {
                    "id": automation_id,
                    "alias": item.get("alias"),
                    "description": item.get("description", ""),
                    "enabled": None if state is None else state.get("state") == "on",
                    "running": attributes.get("current"),
                    "entity_id": None if state is None else state.get("entity_id"),
                    "trigger_summary": summarize_section(item, "triggers", "trigger"),
                    "condition_summary": summarize_section(item, "conditions", "condition"),
                    "action_summary": summarize_section(item, "actions", "action"),
                }
            )
        return result

    def get(self, automation_id: str) -> dict[str, Any]:
        for item in self._read():
            if str(item.get("id")) == automation_id:
                return deepcopy(item)
        raise ValidationError(f"AI-managed automation not found: {automation_id}")

    async def preview(self, candidate: dict[str, Any] | str) -> dict[str, Any]:
        item = parse_candidate(candidate)
        current = self._read()
        ensure_id(item, {str(entry["id"]) for entry in current})
        validate_automation(item)
        warnings = await self.ha.reference_warnings(item)
        return {"valid": True, "normalized": item, "warnings": warnings}

    async def _restore_after_failure(self, old_bytes: bytes, *, error: str) -> dict[str, Any]:
        atomic_write(self.path, old_bytes)
        restored = self._read_bytes()
        restored_verified = restored == old_bytes
        restore_validation: dict[str, Any] | None = None
        restore_reload: str | None = None
        if self.ha.configured:
            try:
                restore_validation = await self.ha.validate_config()
                if restore_validation.get("valid"):
                    await self.ha.reload_automations()
                    restore_reload = "reloaded"
            except HAAPIError as exc:
                restore_reload = f"failed: {exc}"
        return {
            "rolled_back": True,
            "error": error,
            "restoration_verified": restored_verified,
            "restoration_validation": restore_validation,
            "restoration_reload": restore_reload,
        }

    async def _transaction(
        self,
        *,
        operation: str,
        automation_id: str | None,
        reason: str,
        build: Callable[[AutomationList], AutomationList],
    ) -> dict[str, Any]:
        async with self.async_lock:
            await asyncio.to_thread(self.lock.acquire, timeout=30)
            try:
                old_bytes = self._read_bytes()
                old_items = load_yaml_list(old_bytes.decode("utf-8"))
                backup = create_backup(
                    self.backup_dir,
                    old_bytes,
                    reason=reason,
                    operation=operation,
                    automation_id=automation_id,
                )
                new_items = build(deepcopy(old_items))
                validate_collection(new_items)
                new_bytes = dump_yaml_list(new_items).encode("utf-8")
                atomic_write(self.path, new_bytes)
                before_hash = sha256_bytes(old_bytes)
                after_hash = sha256_bytes(new_bytes)
                diff = self._diff(old_bytes, new_bytes, "current", "candidate")
                try:
                    validation = await self.ha.validate_config()
                except HAAPIError as exc:
                    rollback = await self._restore_after_failure(
                        old_bytes, error=f"Home Assistant validation unavailable: {exc}"
                    )
                    self._audit(
                        operation=operation,
                        automation_id=automation_id,
                        success=False,
                        before_hash=before_hash,
                        after_hash=after_hash,
                        validation="unavailable",
                        backup=backup["filename"],
                        rolled_back=True,
                    )
                    return {
                        "success": False,
                        "operation": operation,
                        "backup": backup,
                        "diff": diff,
                        **rollback,
                    }
                if not validation.get("valid"):
                    rollback = await self._restore_after_failure(
                        old_bytes,
                        error=f"Home Assistant rejected configuration: {validation.get('errors')}",
                    )
                    self._audit(
                        operation=operation,
                        automation_id=automation_id,
                        success=False,
                        before_hash=before_hash,
                        after_hash=after_hash,
                        validation=validation,
                        backup=backup["filename"],
                        rolled_back=True,
                    )
                    return {
                        "success": False,
                        "operation": operation,
                        "validation": validation,
                        "backup": backup,
                        "diff": diff,
                        **rollback,
                    }
                try:
                    await self.ha.reload_automations()
                    ha_health = await self.ha.wait_healthy()
                    if not ha_health.get("connected"):
                        raise HAAPIError(
                            f"Home Assistant health verification failed: {ha_health.get('error')}"
                        )
                except HAAPIError as exc:
                    rollback = await self._restore_after_failure(
                        old_bytes, error=f"Reload/health verification failed: {exc}"
                    )
                    self._audit(
                        operation=operation,
                        automation_id=automation_id,
                        success=False,
                        before_hash=before_hash,
                        after_hash=after_hash,
                        validation=validation,
                        backup=backup["filename"],
                        rolled_back=True,
                    )
                    return {
                        "success": False,
                        "operation": operation,
                        "validation": validation,
                        "backup": backup,
                        "diff": diff,
                        **rollback,
                    }
                self._audit(
                    operation=operation,
                    automation_id=automation_id,
                    success=True,
                    before_hash=before_hash,
                    after_hash=after_hash,
                    validation=validation,
                    backup=backup["filename"],
                    rolled_back=False,
                )
                return {
                    "success": True,
                    "operation": operation,
                    "automation_id": automation_id,
                    "before_hash": before_hash,
                    "after_hash": after_hash,
                    "validation": validation,
                    "reloaded": True,
                    "home_assistant": ha_health,
                    "backup": backup,
                    "diff": diff,
                }
            finally:
                self.lock.release()

    async def create(
        self, candidate: dict[str, Any] | str, reason: str = "create automation"
    ) -> dict[str, Any]:
        item = parse_candidate(candidate)
        existing_ids = {str(entry["id"]) for entry in self._read()}
        automation_id = ensure_id(item, existing_ids)
        if "initial_state" not in item:
            item["initial_state"] = False
        validate_automation(item)

        def build(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
            if automation_id in {str(entry["id"]) for entry in items}:
                raise ValidationError(f"Duplicate automation id: {automation_id}")
            items.append(item)
            return items

        return await self._transaction(
            operation="create",
            automation_id=automation_id,
            reason=reason,
            build=build,
        )

    async def update(
        self,
        automation_id: str,
        replacement: dict[str, Any] | str | None = None,
        patch: dict[str, Any] | None = None,
        reason: str = "update automation",
    ) -> dict[str, Any]:
        if (replacement is None) == (patch is None):
            raise ValidationError("Provide exactly one of replacement or patch")
        parsed_replacement = parse_candidate(replacement) if replacement is not None else None

        def build(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
            for index, current in enumerate(items):
                if str(current.get("id")) != automation_id:
                    continue
                if parsed_replacement is not None:
                    updated = deepcopy(parsed_replacement)
                else:
                    updated = deepcopy(current)
                    updated.update(deepcopy(patch or {}))
                    updated = parse_candidate(updated)
                updated["id"] = automation_id
                validate_automation(updated)
                items[index] = updated
                return items
            raise ValidationError(f"AI-managed automation not found: {automation_id}")

        return await self._transaction(
            operation="update",
            automation_id=automation_id,
            reason=reason,
            build=build,
        )

    async def delete(self, automation_id: str, reason: str = "delete automation") -> dict[str, Any]:
        loaded_entity = (
            await self.ha.find_automation_entity(automation_id) if self.ha.configured else None
        )

        def build(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
            remaining = [item for item in items if str(item.get("id")) != automation_id]
            if len(remaining) == len(items):
                raise ValidationError(f"AI-managed automation not found: {automation_id}")
            return remaining

        result = await self._transaction(
            operation="delete",
            automation_id=automation_id,
            reason=reason,
            build=build,
        )
        if result.get("success") and loaded_entity:
            entity_id = loaded_entity["entity_id"]
            try:
                cleanup = await self.ha.remove_entity_registry_entry(entity_id)
                result["entity_registry_cleanup"] = cleanup
                self._audit(
                    operation="entity_registry_cleanup",
                    automation_id=automation_id,
                    entity_id=entity_id,
                    success=True,
                    before_hash=result.get("after_hash"),
                    after_hash=result.get("after_hash"),
                    validation="not_applicable",
                    backup=None,
                )
            except HAAPIError as exc:
                result["entity_registry_cleanup"] = {
                    "entity_id": entity_id,
                    "removed": False,
                    "warning": str(exc),
                }
                self._audit(
                    operation="entity_registry_cleanup",
                    automation_id=automation_id,
                    entity_id=entity_id,
                    success=False,
                    before_hash=result.get("after_hash"),
                    after_hash=result.get("after_hash"),
                    validation="not_applicable",
                    backup=None,
                    error=str(exc),
                )
        return result

    async def validate_home_assistant(self) -> dict[str, Any]:
        return await self.ha.validate_config()

    async def reload(self) -> dict[str, Any]:
        async def action() -> dict[str, Any]:
            await self.ha.reload_automations()
            health = await self.ha.wait_healthy()
            return {"reloaded": True, "home_assistant": health}

        return await self._runtime_mutation("reload", None, action)

    async def enable(self, automation_id: str) -> dict[str, Any]:
        async def action() -> dict[str, Any]:
            self.get(automation_id)
            return await self.ha.set_automation_enabled(automation_id, True)

        return await self._runtime_mutation("enable", automation_id, action)

    async def disable(self, automation_id: str) -> dict[str, Any]:
        async def action() -> dict[str, Any]:
            self.get(automation_id)
            return await self.ha.set_automation_enabled(automation_id, False)

        return await self._runtime_mutation("disable", automation_id, action)

    async def trigger(self, automation_id: str, honor_conditions: bool = True) -> dict[str, Any]:
        async def action() -> dict[str, Any]:
            self.get(automation_id)
            return await self.ha.trigger_automation(automation_id, honor_conditions)

        return await self._runtime_mutation("trigger", automation_id, action)

    def backups(self) -> AutomationList:
        return list_backups(self.backup_dir)

    def diff(
        self,
        candidate: dict[str, Any] | str | None = None,
        backup_filename: str | None = None,
    ) -> dict[str, Any]:
        if (candidate is None) == (backup_filename is None):
            raise ValidationError("Provide exactly one of candidate or backup_filename")
        current = self._read_bytes()
        if backup_filename is not None:
            path = resolve_backup(self.backup_dir, backup_filename)
            other = path.read_bytes()
            load_yaml_list(other.decode("utf-8"))
            name = backup_filename
        else:
            item = parse_candidate(candidate or {})
            validate_automation(item, require_id=False)
            other = dump_yaml_list([item]).encode()
            name = "candidate"
        return {
            "current_hash": sha256_bytes(current),
            "comparison_hash": sha256_bytes(other),
            "diff": self._diff(current, other, "current", name),
        }

    async def rollback(
        self, backup_filename: str, reason: str = "rollback automation file"
    ) -> dict[str, Any]:
        path = resolve_backup(self.backup_dir, backup_filename)
        restored_items = load_yaml_list(path.read_text())

        def build(_: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return deepcopy(restored_items)

        result = await self._transaction(
            operation="rollback",
            automation_id=None,
            reason=reason,
            build=build,
        )
        result["restored_backup"] = backup_filename
        return result
