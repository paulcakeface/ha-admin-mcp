from __future__ import annotations

import logging
from pathlib import Path

import pytest

from app.automations import AutomationManager


class FakeHA:
    configured = True

    def __init__(self, *, valid: bool = True) -> None:
        self.valid = valid
        self.reload_count = 0

    async def validate_config(self):
        return {
            "valid": self.valid,
            "result": "valid" if self.valid else "invalid",
            "errors": None if self.valid else "deliberate test failure",
        }

    async def reload_automations(self):
        self.reload_count += 1
        return {}

    async def wait_healthy(self):
        return {"connected": True, "version": "test"}

    async def health(self):
        return {
            "connected": True,
            "version": "test",
            "config_validation_available": True,
            "error": None,
        }

    async def reference_warnings(self, candidate):
        return []

    async def automation_states(self):
        return []

    async def find_automation_entity(self, automation_id):
        return {
            "entity_id": "automation.unit_test",
            "state": "off",
            "attributes": {"id": automation_id},
        }

    async def remove_entity_registry_entry(self, entity_id):
        return {"entity_id": entity_id, "removed": True}

    async def set_automation_enabled(self, automation_id, enabled):
        return {
            "automation_id": automation_id,
            "entity_id": "automation.unit_test",
            "enabled": enabled,
            "state": "on" if enabled else "off",
        }

    async def trigger_automation(self, automation_id, honor_conditions=True):
        return {
            "automation_id": automation_id,
            "entity_id": "automation.unit_test",
            "triggered": True,
            "conditions_honored": honor_conditions,
        }


@pytest.fixture
def candidate():
    return {
        "alias": "Unit test automation",
        "description": "Does not control a device",
        "triggers": [],
        "conditions": [],
        "actions": [{"event": "ha_admin_mcp_unit_test"}],
        "mode": "single",
    }


@pytest.fixture
def manager(tmp_path: Path):
    automation_file = tmp_path / "ai" / "ai_automations.yaml"
    automation_file.parent.mkdir()
    automation_file.write_text("[]\n")
    logger = logging.getLogger(f"test.{id(tmp_path)}")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    return AutomationManager(
        automation_file,
        tmp_path / "backups",
        FakeHA(),
        logger,
    )
