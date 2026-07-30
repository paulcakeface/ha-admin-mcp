from __future__ import annotations

import pytest

from app.auth import StaticBearerTokenVerifier


@pytest.mark.asyncio
async def test_static_bearer_accepts_only_exact_token():
    token = "a" * 64
    verifier = StaticBearerTokenVerifier(token)

    accepted = await verifier.verify_token(token)
    assert accepted is not None
    assert accepted.client_id == "static-bearer-client"
    assert accepted.scopes == ["mcp"]
    assert accepted.token == "[redacted]"
    assert await verifier.verify_token("b" * 64) is None


def test_static_bearer_rejects_short_secret():
    with pytest.raises(ValueError, match="at least 32 bytes"):
        StaticBearerTokenVerifier("too-short")


@pytest.mark.asyncio
async def test_invalid_bearer_attempts_are_throttled(monkeypatch):
    delays: list[float] = []

    async def record_sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr("app.auth.asyncio.sleep", record_sleep)
    verifier = StaticBearerTokenVerifier("a" * 64, burst=1)

    assert await verifier.verify_token("b" * 64) is None
    assert delays == []
    assert await verifier.verify_token("c" * 64) is None
    assert delays == [0.1]
