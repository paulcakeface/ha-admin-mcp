from __future__ import annotations

from typing import Any

import uvicorn
from mcp.server import MCPServer
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth import StaticBearerTokenVerifier
from app.automations import AutomationManager, configure_audit_logger
from app.homeassistant import HomeAssistantClient
from app.models import Settings

settings = Settings.from_env()
ha = HomeAssistantClient(settings.ha_url, settings.ha_token)
audit_logger = configure_audit_logger(
    settings.log_dir,
    settings.log_level,
    [settings.ha_token, settings.mcp_client_token],
)
manager = AutomationManager(settings.automations_file, settings.backup_dir, ha, audit_logger)

mcp = MCPServer(
    "ha-admin-mcp",
    description="Safely manages only the isolated Home Assistant AI automation file.",
    instructions=(
        "This server manages only ai_automations.yaml. It cannot read or mutate "
        "Home Assistant's UI-managed automations.yaml."
    ),
    version="0.1.0",
    log_level=settings.log_level,
    token_verifier=StaticBearerTokenVerifier(settings.mcp_client_token),
    auth=AuthSettings(
        issuer_url=AnyHttpUrl(settings.mcp_issuer_url),
        resource_server_url=None,
        required_scopes=["mcp"],
    ),
)


@mcp.custom_route("/healthz", methods=["GET"], include_in_schema=False)
async def healthz(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


class SecurityHeadersMiddleware:
    """Prevent caching and basic content-type sniffing on every HTTP response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.extend(
                    [
                        (b"cache-control", b"no-store, no-cache, max-age=0"),
                        (b"pragma", b"no-cache"),
                        (b"x-content-type-options", b"nosniff"),
                    ]
                )
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_security_headers)


@mcp.tool()
async def ha_health() -> dict[str, Any]:
    """Return MCP, Home Assistant API, validation, and AI file health."""
    return await manager.health()


@mcp.tool()
async def list_ai_automations() -> list[dict[str, Any]]:
    """List only automations stored in ai_automations.yaml."""
    return await manager.list()


@mcp.tool()
def get_ai_automation(automation_id: str) -> dict[str, Any]:
    """Return one complete AI-managed automation by its stable id."""
    return manager.get(automation_id)


@mcp.tool()
async def preview_ai_automation(
    automation: dict[str, Any] | str,
) -> dict[str, Any]:
    """Validate and normalize an automation without changing any file."""
    return await manager.preview(automation)


@mcp.tool()
async def create_ai_automation(
    automation: dict[str, Any] | str,
    reason: str = "create automation",
) -> dict[str, Any]:
    """Create an isolated automation transactionally; defaults to disabled."""
    return await manager.create(automation, reason)


@mcp.tool()
async def update_ai_automation(
    automation_id: str,
    replacement: dict[str, Any] | str | None = None,
    patch: dict[str, Any] | None = None,
    reason: str = "update automation",
) -> dict[str, Any]:
    """Replace or shallow-patch one AI-managed automation transactionally."""
    return await manager.update(automation_id, replacement, patch, reason)


@mcp.tool()
async def delete_ai_automation(
    automation_id: str,
    reason: str = "delete automation",
) -> dict[str, Any]:
    """Delete one AI-managed automation transactionally."""
    return await manager.delete(automation_id, reason)


@mcp.tool()
async def enable_ai_automation(automation_id: str) -> dict[str, Any]:
    """Enable a loaded automation whose id exists in ai_automations.yaml."""
    return await manager.enable(automation_id)


@mcp.tool()
async def disable_ai_automation(automation_id: str) -> dict[str, Any]:
    """Disable a loaded automation whose id exists in ai_automations.yaml."""
    return await manager.disable(automation_id)


@mcp.tool()
async def trigger_ai_automation(
    automation_id: str, honor_conditions: bool = True
) -> dict[str, Any]:
    """Trigger an AI-managed automation through Home Assistant."""
    return await manager.trigger(automation_id, honor_conditions)


@mcp.tool()
async def validate_home_assistant() -> dict[str, Any]:
    """Run Home Assistant's documented full configuration validation API."""
    return await manager.validate_home_assistant()


@mcp.tool()
async def reload_ai_automations() -> dict[str, Any]:
    """Reload Home Assistant automations without restarting Home Assistant."""
    return await manager.reload()


@mcp.tool()
def diff_ai_automations(
    candidate: dict[str, Any] | str | None = None,
    backup_filename: str | None = None,
) -> dict[str, Any]:
    """Diff the current AI file against a candidate or a named backup."""
    return manager.diff(candidate, backup_filename)


@mcp.tool()
def list_ai_automation_backups() -> list[dict[str, Any]]:
    """List safe timestamped backups and their hashes."""
    return manager.backups()


@mcp.tool()
async def rollback_ai_automations(
    backup_filename: str,
    reason: str = "rollback automation file",
) -> dict[str, Any]:
    """Restore a named backup transactionally, after backing up current state."""
    return await manager.rollback(backup_filename, reason)


def main() -> None:
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=list(settings.allowed_hosts),
        allowed_origins=list(settings.allowed_origins),
    )
    app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        max_request_body_size=1024 * 1024,
        transport_security=security,
        host=settings.host,
    )
    uvicorn.run(
        SecurityHeadersMiddleware(app),
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
