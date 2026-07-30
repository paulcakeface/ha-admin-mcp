from __future__ import annotations

import pytest

from app.homeassistant import HomeAssistantClient


@pytest.mark.asyncio
async def test_service_calls_use_documented_flat_service_data(monkeypatch):
    client = HomeAssistantClient("http://home-assistant.test", "test-token")
    calls = []

    async def request(method, path, json=None):
        calls.append((method, path, json))
        if path == "/api/states":
            return [
                {
                    "entity_id": "automation.test",
                    "state": "off",
                    "attributes": {"id": "ai_test"},
                }
            ]
        if path == "/api/states/automation.test":
            return {
                "entity_id": "automation.test",
                "state": "on",
                "attributes": {"id": "ai_test"},
            }
        return []

    monkeypatch.setattr(client, "_request", request)
    await client.set_automation_enabled("ai_test", True)
    await client.trigger_automation("ai_test", honor_conditions=True)
    assert (
        "POST",
        "/api/services/automation/turn_on",
        {"entity_id": "automation.test"},
    ) in calls
    assert (
        "POST",
        "/api/services/automation/trigger",
        {"entity_id": "automation.test", "skip_condition": False},
    ) in calls
