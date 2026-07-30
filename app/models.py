from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


@dataclass(frozen=True)
class Settings:
    ha_url: str
    ha_token: str
    mcp_client_token: str
    mcp_issuer_url: str
    allowed_hosts: tuple[str, ...]
    allowed_origins: tuple[str, ...]
    automations_file: Path
    backup_dir: Path
    log_dir: Path
    log_level: LogLevel
    host: str
    port: int

    @classmethod
    def from_env(cls) -> Settings:
        mcp_client_token = os.getenv("MCP_CLIENT_TOKEN", "")
        if len(mcp_client_token.encode("utf-8")) < 32:
            raise ValueError("MCP_CLIENT_TOKEN must contain at least 32 bytes")
        log_level = os.getenv("LOG_LEVEL", "INFO").upper()
        if log_level not in VALID_LOG_LEVELS:
            raise ValueError("LOG_LEVEL must be one of DEBUG, INFO, WARNING, ERROR, or CRITICAL")

        def csv_setting(name: str, default: str) -> tuple[str, ...]:
            values = tuple(
                value.strip() for value in os.getenv(name, default).split(",") if value.strip()
            )
            if not values:
                raise ValueError(f"{name} must contain at least one value")
            return values

        return cls(
            ha_url=os.getenv("HA_URL", "").rstrip("/"),
            ha_token=os.getenv("HA_TOKEN", ""),
            mcp_client_token=mcp_client_token,
            mcp_issuer_url=os.getenv("MCP_ISSUER_URL", "http://127.0.0.1:8765").rstrip("/"),
            allowed_hosts=csv_setting("MCP_ALLOWED_HOSTS", "127.0.0.1:*,localhost:*"),
            allowed_origins=csv_setting(
                "MCP_ALLOWED_ORIGINS",
                "http://127.0.0.1:*,http://localhost:*",
            ),
            automations_file=Path(os.getenv("HA_AUTOMATIONS_FILE", "/ha-ai/ai_automations.yaml")),
            backup_dir=Path(os.getenv("BACKUP_DIR", "/data/backups")),
            log_dir=Path(os.getenv("LOG_DIR", "/data/logs")),
            log_level=cast(LogLevel, log_level),
            host=os.getenv("MCP_HOST", "0.0.0.0"),
            port=int(os.getenv("MCP_PORT", "8000")),
        )
