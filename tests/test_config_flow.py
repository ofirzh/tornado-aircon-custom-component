"""Tests for the Tornado integration config and options flows."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tornado.aux_cloud import AuxAuthError, AuxNetworkError
from custom_components.tornado.const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_REGION,
    DOMAIN,
)

USER_INPUT = {
    CONF_EMAIL: "test@example.com",
    CONF_PASSWORD: "secret",
    CONF_REGION: "eu",
}


@pytest.fixture
def mock_client() -> Generator[MagicMock]:
    """Patch the AUX Cloud client used for credential validation."""
    client = MagicMock()
    client.login = AsyncMock()
    client.close = AsyncMock()
    with patch(
        "custom_components.tornado.config_flow.DnaClient", return_value=client
    ) as factory:
        client.factory = factory
        yield client


@pytest.fixture(autouse=True)
def mock_setup_entry() -> Generator[AsyncMock]:
    """Do not set up the integration after a flow creates an entry."""
    with patch(
        "custom_components.tornado.async_setup_entry", return_value=True
    ) as setup:
        yield setup


async def _start_user_flow(hass: HomeAssistant) -> dict:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def test_user_flow_success(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """Valid credentials create an entry keyed by email."""
    result = await _start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == USER_INPUT[CONF_EMAIL]
    assert result["data"] == USER_INPUT
    assert result["result"].unique_id == USER_INPUT[CONF_EMAIL]
    mock_client.factory.assert_called_once()
    assert mock_client.factory.call_args.kwargs["region"] == "eu"
    credentials = mock_client.login.call_args.args[0]
    assert credentials.username == USER_INPUT[CONF_EMAIL]
    mock_client.close.assert_awaited_once()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (AuxAuthError("bad password"), "invalid_auth"),
        (AuxNetworkError("offline"), "cannot_connect"),
        (RuntimeError("boom"), "unknown"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    mock_client: MagicMock,
    error: Exception,
    expected: str,
) -> None:
    """Login failures are mapped to form errors and the client is closed."""
    mock_client.login.side_effect = error
    result = await _start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": expected}
    mock_client.close.assert_awaited_once()


async def test_user_flow_already_configured(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    """A second entry for the same account aborts without logging in."""
    MockConfigEntry(
        domain=DOMAIN, data=USER_INPUT, unique_id=USER_INPUT[CONF_EMAIL]
    ).add_to_hass(hass)

    result = await _start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_client.login.assert_not_called()


async def test_options_flow(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """The options flow validates the account against the chosen region."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=USER_INPUT, unique_id=USER_INPUT[CONF_EMAIL]
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_REGION: "usa"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_REGION: "usa"}
    assert mock_client.factory.call_args.kwargs["region"] == "usa"


async def test_options_flow_cannot_connect(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    """A failed login keeps the options form open with an error."""
    mock_client.login.side_effect = AuxNetworkError("offline")
    entry = MockConfigEntry(
        domain=DOMAIN, data=USER_INPUT, unique_id=USER_INPUT[CONF_EMAIL]
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_REGION: "usa"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
