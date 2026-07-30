from __future__ import annotations

import os

import pytest

from app.homeassistant import HomeAssistantClient

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_real_ha_health_read_only():
    url = os.getenv("HA_INTEGRATION_URL")
    token = os.getenv("HA_INTEGRATION_TOKEN")
    if not url or not token:
        pytest.skip("Set HA_INTEGRATION_URL and HA_INTEGRATION_TOKEN")
    health = await HomeAssistantClient(url, token).health()
    assert health["connected"] is True
    assert health["version"]


@pytest.mark.asyncio
async def test_real_ha_configuration_validation_only():
    url = os.getenv("HA_INTEGRATION_URL")
    token = os.getenv("HA_INTEGRATION_TOKEN")
    if not url or not token:
        pytest.skip("Set HA_INTEGRATION_URL and HA_INTEGRATION_TOKEN")
    result = await HomeAssistantClient(url, token).validate_config()
    assert result["valid"] is True
