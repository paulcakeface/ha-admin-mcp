"""Credential-gated live acceptance test.

This script mutates only the isolated AI file and always attempts cleanup.
It never reads or writes Home Assistant's UI-managed automations.yaml.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

MCP_URL = os.getenv("HA_ADMIN_MCP_URL", "http://127.0.0.1:8765/mcp")
HA_URL = os.getenv("HA_INTEGRATION_URL", "http://127.0.0.1:8123").rstrip("/")
HA_TOKEN = os.getenv("HA_INTEGRATION_TOKEN", "")
MCP_CLIENT_TOKEN = os.getenv("MCP_CLIENT_TOKEN", "")
AUTOMATION_ID = "ai_ha_admin_mcp_acceptance"


def payload(result: Any) -> Any:
    if result.is_error:
        raise RuntimeError(f"MCP tool error: {result.content}")
    structured = result.structured_content
    if isinstance(structured, dict) and set(structured) == {"result"}:
        return structured["result"]
    return structured


async def ha_state(entity_id: str) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {HA_TOKEN}"}
    async with httpx.AsyncClient(headers=headers, timeout=15) as client:
        response = await client.get(f"{HA_URL}/api/states/{entity_id}")
        response.raise_for_status()
        return response.json()


async def ha_state_status(entity_id: str) -> int:
    headers = {"Authorization": f"Bearer {HA_TOKEN}"}
    async with httpx.AsyncClient(headers=headers, timeout=15) as client:
        response = await client.get(f"{HA_URL}/api/states/{entity_id}")
        return response.status_code


async def wait_for_entity(client: ClientSession) -> str:
    for _ in range(30):
        entries = payload(await client.call_tool("list_ai_automations", {}))
        for entry in entries:
            if entry["id"] == AUTOMATION_ID and entry.get("entity_id"):
                return entry["entity_id"]
        await asyncio.sleep(1)
    raise RuntimeError("Acceptance automation entity did not appear")


async def main() -> None:
    if not HA_TOKEN:
        raise SystemExit("Set HA_INTEGRATION_TOKEN without placing it in shell history")
    if not MCP_CLIENT_TOKEN:
        raise SystemExit("Set MCP_CLIENT_TOKEN without placing it in shell history")

    original = {
        "id": AUTOMATION_ID,
        "alias": "HA Admin MCP harmless acceptance test",
        "description": "Temporary; logs one harmless acceptance message",
        "triggers": [],
        "conditions": [],
        "actions": [
            {
                "action": "system_log.write",
                "data": {
                    "level": "info",
                    "message": "ha-admin-mcp harmless live acceptance trigger",
                },
            }
        ],
        "mode": "single",
    }
    headers = {"Authorization": f"Bearer {MCP_CLIENT_TOKEN}"}
    async with httpx2.AsyncClient(headers=headers, timeout=30.0) as http_client:
        async with streamable_http_client(MCP_URL, http_client=http_client) as streams:
            async with ClientSession(*streams) as client:
                await client.initialize()
                await run_acceptance(client, original)


async def run_acceptance(client: ClientSession, original: dict[str, Any]) -> None:
    health = payload(await client.call_tool("ha_health", {}))
    assert health["home_assistant"]["connected"] is True

    invalid = await client.call_tool(
        "preview_ai_automation",
        {"automation": {"alias": "Deliberately invalid", "triggers": []}},
    )
    assert invalid.is_error is True

    created = False
    try:
        create = payload(
            await client.call_tool(
                "create_ai_automation",
                {"automation": original, "reason": "live acceptance create"},
            )
        )
        assert create["success"] is True
        created = True
        assert create["validation"]["valid"] is True
        assert create["backup"]

        entity_id = await wait_for_entity(client)
        enable = payload(
            await client.call_tool("enable_ai_automation", {"automation_id": AUTOMATION_ID})
        )
        assert enable["enabled"] is True

        before = await ha_state(entity_id)
        trigger = payload(
            await client.call_tool(
                "trigger_ai_automation",
                {"automation_id": AUTOMATION_ID, "honor_conditions": True},
            )
        )
        assert trigger["triggered"] is True
        for _ in range(20):
            after = await ha_state(entity_id)
            if (after.get("attributes") or {}).get("last_triggered") != (
                before.get("attributes") or {}
            ).get("last_triggered"):
                break
            await asyncio.sleep(0.5)
        else:
            raise RuntimeError("last_triggered did not change")

        disable = payload(
            await client.call_tool("disable_ai_automation", {"automation_id": AUTOMATION_ID})
        )
        assert disable["enabled"] is False

        update = payload(
            await client.call_tool(
                "update_ai_automation",
                {
                    "automation_id": AUTOMATION_ID,
                    "patch": {"description": "Temporary acceptance update"},
                    "reason": "live acceptance update",
                },
            )
        )
        assert update["success"] is True
        pre_update_backup = update["backup"]["filename"]

        rollback = payload(
            await client.call_tool(
                "rollback_ai_automations",
                {
                    "backup_filename": pre_update_backup,
                    "reason": "live acceptance rollback",
                },
            )
        )
        assert rollback["success"] is True
        restored = payload(
            await client.call_tool("get_ai_automation", {"automation_id": AUTOMATION_ID})
        )
        assert restored["description"] == original["description"]

        delete = payload(
            await client.call_tool(
                "delete_ai_automation",
                {
                    "automation_id": AUTOMATION_ID,
                    "reason": "live acceptance cleanup",
                },
            )
        )
        assert delete["success"] is True
        created = False
        assert delete["entity_registry_cleanup"]["removed"] is True
        for _ in range(20):
            if await ha_state_status(entity_id) == 404:
                break
            await asyncio.sleep(0.5)
        else:
            raise RuntimeError("Deleted acceptance entity still has a state")
        print(
            {
                "success": True,
                "automation_id": AUTOMATION_ID,
                "entity_id": entity_id,
                "completed_at_epoch": time.time(),
            }
        )
    finally:
        if created:
            cleanup = payload(
                await client.call_tool(
                    "delete_ai_automation",
                    {
                        "automation_id": AUTOMATION_ID,
                        "reason": "live acceptance emergency cleanup",
                    },
                )
            )
            if not cleanup.get("success"):
                raise RuntimeError(f"Emergency cleanup failed: {cleanup}")


if __name__ == "__main__":
    asyncio.run(main())
