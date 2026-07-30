from __future__ import annotations

import pytest

from app.models import Settings


def test_settings_use_safe_local_transport_defaults(monkeypatch):
    monkeypatch.setenv("MCP_CLIENT_TOKEN", "a" * 64)
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("MCP_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("MCP_ISSUER_URL", raising=False)

    settings = Settings.from_env()

    assert settings.mcp_issuer_url == "http://127.0.0.1:8765"
    assert settings.allowed_hosts == ("127.0.0.1:*", "localhost:*")
    assert settings.allowed_origins == (
        "http://127.0.0.1:*",
        "http://localhost:*",
    )


def test_settings_accept_custom_transport_allowlists(monkeypatch):
    monkeypatch.setenv("MCP_CLIENT_TOKEN", "a" * 64)
    monkeypatch.setenv(
        "MCP_ALLOWED_HOSTS",
        "127.0.0.1:*, ha-admin.example.com",
    )
    monkeypatch.setenv(
        "MCP_ALLOWED_ORIGINS",
        "http://127.0.0.1:*, https://ha-admin.example.com",
    )
    monkeypatch.setenv("MCP_ISSUER_URL", "https://ha-admin.example.com/")

    settings = Settings.from_env()

    assert settings.mcp_issuer_url == "https://ha-admin.example.com"
    assert settings.allowed_hosts == (
        "127.0.0.1:*",
        "ha-admin.example.com",
    )
    assert settings.allowed_origins == (
        "http://127.0.0.1:*",
        "https://ha-admin.example.com",
    )


def test_settings_reject_missing_mcp_client_token(monkeypatch):
    monkeypatch.delenv("MCP_CLIENT_TOKEN", raising=False)

    with pytest.raises(ValueError, match="at least 32 bytes"):
        Settings.from_env()


def test_settings_reject_unknown_log_level(monkeypatch):
    monkeypatch.setenv("MCP_CLIENT_TOKEN", "a" * 64)
    monkeypatch.setenv("LOG_LEVEL", "VERBOSE")

    with pytest.raises(ValueError, match="LOG_LEVEL"):
        Settings.from_env()
