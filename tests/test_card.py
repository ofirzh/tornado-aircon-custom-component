"""The integration serves its dashboard card and loads it in the frontend."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.setup import async_setup_component

from custom_components.tornado import CARD_URL
from custom_components.tornado.const import DOMAIN

from .helpers import make_api

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.typing import ClientSessionGenerator


async def test_card_is_served_and_registered(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    """The card JS is served and added to the frontend's extra modules."""
    with patch("custom_components.tornado.DnaClient", return_value=make_api([])):
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()

    urls = [u for u in hass.data[DATA_EXTRA_MODULE_URL].urls if u.startswith(CARD_URL)]
    assert len(urls) == 1
    assert "?v=" in urls[0]

    client = await hass_client()
    response = await client.get(CARD_URL)
    assert response.status == 200
    body = await response.text()
    assert 'customElements.define("tornado-ac-card"' in body
