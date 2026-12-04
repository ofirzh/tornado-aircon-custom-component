"""The integration serves its dashboard card and loads it in the frontend."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.setup import async_setup_component

from custom_components.tornado import CARD_URL
from custom_components.tornado.const import DOMAIN

from .helpers import make_api

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.typing import ClientSessionGenerator


async def _setup(hass: HomeAssistant) -> None:
    with patch("custom_components.tornado.DnaClient", return_value=make_api([])):
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()


def _card_resources(hass: HomeAssistant) -> list[dict]:
    return [
        item
        for item in hass.data[LOVELACE_DATA].resources.async_items()
        if item["url"].startswith(CARD_URL)
    ]


def _card_extra_urls(hass: HomeAssistant) -> list[str]:
    return [u for u in hass.data[DATA_EXTRA_MODULE_URL].urls if u.startswith(CARD_URL)]


async def test_card_is_served_and_added_as_resource(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    """The card JS is served and kept in the dashboard resources (cast loads those)."""
    await _setup(hass)

    resources = _card_resources(hass)
    assert len(resources) == 1
    assert resources[0]["type"] == "module"
    assert "?v=" in resources[0]["url"]
    # Loaded as a resource, so not also as an extra module (no double load).
    assert _card_extra_urls(hass) == []

    client = await hass_client()
    response = await client.get(CARD_URL)
    assert response.status == 200
    body = await response.text()
    assert 'customElements.define("tornado-ac-card"' in body


async def test_stale_resource_is_updated_not_duplicated(hass: HomeAssistant) -> None:
    """An older card resource gets the current version instead of a second entry."""
    assert await async_setup_component(hass, "lovelace", {})
    resources = hass.data[LOVELACE_DATA].resources
    await resources.async_create_item({"res_type": "js", "url": f"{CARD_URL}?v=old"})

    await _setup(hass)

    items = _card_resources(hass)
    assert len(items) == 1
    assert items[0]["type"] == "module"
    assert items[0]["url"] != f"{CARD_URL}?v=old"


async def test_yaml_resources_fall_back_to_extra_module(hass: HomeAssistant) -> None:
    """With read-only YAML resources the card is loaded as an extra module."""
    assert await async_setup_component(
        hass, "lovelace", {"lovelace": {"resource_mode": "yaml"}}
    )

    await _setup(hass)

    urls = _card_extra_urls(hass)
    assert len(urls) == 1
    assert "?v=" in urls[0]
