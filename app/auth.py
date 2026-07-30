from __future__ import annotations

import asyncio
import hmac
import time
from collections import deque

from mcp.server.auth.provider import AccessToken


class StaticBearerTokenVerifier:
    """Verify one static bearer token without retaining it in request state.

    Valid credentials are never delayed. Repeated invalid bearer credentials
    receive a bounded delay after a small burst, which limits brute-force and
    log-amplification traffic without throttling normal multi-tool workflows.
    """

    def __init__(
        self,
        expected_token: str,
        *,
        burst: int = 10,
        window_seconds: float = 60.0,
        maximum_delay_seconds: float = 1.0,
    ) -> None:
        if len(expected_token.encode("utf-8")) < 32:
            raise ValueError("MCP_CLIENT_TOKEN must contain at least 32 bytes")
        self._expected_token = expected_token.encode("utf-8")
        self._burst = burst
        self._window_seconds = window_seconds
        self._maximum_delay_seconds = maximum_delay_seconds
        maximum_penalty_steps = max(1, int(maximum_delay_seconds / 0.1))
        self._failures: deque[float] = deque(maxlen=burst + maximum_penalty_steps)
        self._failure_lock = asyncio.Lock()

    async def verify_token(self, token: str) -> AccessToken | None:
        supplied_token = token.encode("utf-8")
        if hmac.compare_digest(supplied_token, self._expected_token):
            return AccessToken(
                token="[redacted]",
                client_id="static-bearer-client",
                scopes=["mcp"],
                claims={"iss": "ha-admin-mcp-static"},
            )

        delay = await self._record_failure()
        if delay:
            await asyncio.sleep(delay)
        return None

    async def _record_failure(self) -> float:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        async with self._failure_lock:
            while self._failures and self._failures[0] < cutoff:
                self._failures.popleft()
            self._failures.append(now)
            excess = max(0, len(self._failures) - self._burst)
        if not excess:
            return 0.0
        return min(self._maximum_delay_seconds, excess * 0.1)
