from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
from websockets.asyncio.client import connect


class HAAPIError(RuntimeError):
    """A safe-to-return Home Assistant API error."""


class HomeAssistantClient:
    def __init__(self, base_url: str, token: str, timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.token)

    async def _request(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        if not self.base_url:
            raise HAAPIError("HA_URL is not configured")
        if not self.token:
            raise HAAPIError("HA_TOKEN is not configured")
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self.timeout,
                follow_redirects=False,
            ) as client:
                response = await client.request(method, path, json=json)
        except httpx.HTTPError as exc:
            raise HAAPIError(f"Home Assistant request failed: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            message = response.text.strip().replace(self.token, "[REDACTED]")[:500]
            raise HAAPIError(
                f"Home Assistant returned HTTP {response.status_code}"
                + (f": {message}" if message else "")
            )
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            return {"text": response.text[:500]}

    async def health(self) -> dict[str, Any]:
        if not self.configured:
            return {
                "connected": False,
                "version": None,
                "config_validation_available": False,
                "error": "HA_TOKEN is not configured"
                if not self.token
                else "HA_URL is not configured",
            }
        try:
            config = await self._request("GET", "/api/config")
            components = config.get("components", [])
            return {
                "connected": True,
                "version": config.get("version"),
                "config_validation_available": (
                    "config" in components or "config.core" in components
                ),
                "error": None,
            }
        except HAAPIError as exc:
            return {
                "connected": False,
                "version": None,
                "config_validation_available": False,
                "error": str(exc),
            }

    async def wait_healthy(self, attempts: int = 5, delay: float = 1.0) -> dict[str, Any]:
        last: dict[str, Any] = {}
        for attempt in range(attempts):
            last = await self.health()
            if last.get("connected"):
                return last
            if attempt + 1 < attempts:
                await asyncio.sleep(delay)
        return last

    async def validate_config(self) -> dict[str, Any]:
        result = await self._request("POST", "/api/config/core/check_config", json={})
        return {
            "valid": result.get("result") == "valid",
            "result": result.get("result"),
            "errors": result.get("errors"),
        }

    async def reload_automations(self) -> Any:
        return await self._request("POST", "/api/services/automation/reload", json={})

    async def automation_states(self) -> list[dict[str, Any]]:
        states = await self._request("GET", "/api/states")
        return [
            state
            for state in states
            if isinstance(state, dict) and str(state.get("entity_id", "")).startswith("automation.")
        ]

    async def find_automation_entity(self, automation_id: str) -> dict[str, Any] | None:
        for state in await self.automation_states():
            attributes = state.get("attributes") or {}
            if str(attributes.get("id", "")) == str(automation_id):
                return state
        return None

    async def set_automation_enabled(self, automation_id: str, enabled: bool) -> dict[str, Any]:
        state = await self.find_automation_entity(automation_id)
        if not state:
            raise HAAPIError(f"No loaded Home Assistant automation entity has id {automation_id}")
        entity_id = state["entity_id"]
        service = "turn_on" if enabled else "turn_off"
        await self._request(
            "POST",
            f"/api/services/automation/{service}",
            json={"entity_id": entity_id},
        )
        updated = await self._request("GET", f"/api/states/{entity_id}")
        return {
            "automation_id": automation_id,
            "entity_id": entity_id,
            "enabled": updated.get("state") == "on",
            "state": updated.get("state"),
        }

    async def trigger_automation(
        self, automation_id: str, honor_conditions: bool = True
    ) -> dict[str, Any]:
        state = await self.find_automation_entity(automation_id)
        if not state:
            raise HAAPIError(f"No loaded Home Assistant automation entity has id {automation_id}")
        entity_id = state["entity_id"]
        await self._request(
            "POST",
            "/api/services/automation/trigger",
            json={
                "entity_id": entity_id,
                "skip_condition": not honor_conditions,
            },
        )
        return {
            "automation_id": automation_id,
            "entity_id": entity_id,
            "triggered": True,
            "conditions_honored": honor_conditions,
        }

    async def remove_entity_registry_entry(self, entity_id: str) -> dict[str, Any]:
        """Best-effort removal through Home Assistant's frontend WebSocket command.

        This is intentionally separate from the file transaction. A failure here
        must never roll back an already validated automation-file deletion.
        """
        if not self.configured:
            raise HAAPIError("Home Assistant API is not configured")
        if self.base_url.startswith("https://"):
            websocket_url = "wss://" + self.base_url.removeprefix("https://")
        elif self.base_url.startswith("http://"):
            websocket_url = "ws://" + self.base_url.removeprefix("http://")
        else:
            raise HAAPIError("HA_URL must use http or https")
        websocket_url += "/api/websocket"
        try:
            async with connect(
                websocket_url,
                open_timeout=15,
                close_timeout=5,
                max_size=1024 * 1024,
            ) as socket:
                hello = json.loads(await socket.recv())
                if hello.get("type") != "auth_required":
                    raise HAAPIError("Unexpected Home Assistant WebSocket greeting")
                await socket.send(json.dumps({"type": "auth", "access_token": self.token}))
                auth = json.loads(await socket.recv())
                if auth.get("type") != "auth_ok":
                    raise HAAPIError("Home Assistant WebSocket authentication failed")
                await socket.send(
                    json.dumps(
                        {
                            "id": 1,
                            "type": "config/entity_registry/remove",
                            "entity_id": entity_id,
                        }
                    )
                )
                response = json.loads(await socket.recv())
        except HAAPIError:
            raise
        except Exception as exc:
            raise HAAPIError(f"Entity registry cleanup failed: {type(exc).__name__}") from exc
        if not response.get("success"):
            error = response.get("error") or {}
            raise HAAPIError(
                f"Entity registry cleanup was rejected: {error.get('code', 'unknown')}"
            )
        return {"entity_id": entity_id, "removed": True}

    async def reference_warnings(self, candidate: dict[str, Any]) -> list[str]:
        from app.validation import extract_references

        entities, services = extract_references(candidate)
        if not entities and not services:
            return []
        if not self.configured:
            return ["Entity and service existence checks skipped: HA_TOKEN is not configured"]
        warnings: list[str] = []
        try:
            states, service_data = await asyncio.gather(
                self._request("GET", "/api/states"),
                self._request("GET", "/api/services"),
            )
            known_entities = {item.get("entity_id") for item in states if isinstance(item, dict)}
            known_services = {
                f"{domain.get('domain')}.{service}"
                for domain in service_data
                if isinstance(domain, dict)
                for service in (domain.get("services") or {})
            }
            for entity_id in sorted(entities - known_entities):
                warnings.append(f"Entity not found: {entity_id}")
            for service in sorted(services - known_services):
                warnings.append(f"Service/action not found: {service}")
        except HAAPIError as exc:
            warnings.append(f"Reference checks unavailable: {exc}")
        return warnings
