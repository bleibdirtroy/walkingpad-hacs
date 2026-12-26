"""Tests für den Config Flow (manuell + Bluetooth-Discovery)."""

from unittest.mock import patch

import pytest
from homeassistant.const import CONF_ADDRESS, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.walkingpad.const import DEFAULT_NAME, DOMAIN

from .conftest import TEST_ADDRESS, TEST_NAME


async def test_user_flow_manual_entry(hass: HomeAssistant):
    """Manuelle Eingabe der MAC-Adresse erstellt einen Eintrag."""
    with patch(
        "custom_components.walkingpad.config_flow._async_find_device",
        return_value=None,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == "user"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_ADDRESS: TEST_ADDRESS, CONF_NAME: TEST_NAME},
        )
        await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == TEST_NAME
    assert result["data"][CONF_ADDRESS] == TEST_ADDRESS


async def test_user_flow_auto_discovery(hass: HomeAssistant):
    """Gefundenes Gerät wird automatisch konfiguriert."""
    with patch(
        "custom_components.walkingpad.config_flow._async_find_device",
        return_value={"address": TEST_ADDRESS, "name": TEST_NAME},
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ADDRESS] == TEST_ADDRESS


async def test_bluetooth_flow(hass: HomeAssistant):
    """Bluetooth-Discovery erstellt direkt einen Eintrag."""
    from types import SimpleNamespace

    # HA übergibt ein BluetoothServiceInfoBleak-Objekt (mit Attributen, kein Dict)
    discovery_info = SimpleNamespace(address=TEST_ADDRESS, name=TEST_NAME)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "bluetooth"},
        data=discovery_info,
    )
    await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == TEST_NAME
    assert result["data"][CONF_ADDRESS] == TEST_ADDRESS


async def test_duplicate_address_aborts(hass: HomeAssistant):
    """Dieselbe MAC-Adresse kann nicht zweimal konfiguriert werden."""
    with patch(
        "custom_components.walkingpad.config_flow._async_find_device",
        return_value=None,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: TEST_ADDRESS}
        )
        await hass.async_block_till_done()
        assert result["type"] == FlowResultType.CREATE_ENTRY

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: TEST_ADDRESS}
        )
        await hass.async_block_till_done()

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow(hass: HomeAssistant, mock_config_entry):
    """Options Flow zeigt das Formular und speichert die Modus-Option."""
    from custom_components.walkingpad.const import CONF_MODE_ON_CONNECT

    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_MODE_ON_CONNECT: False}
    )
    await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options[CONF_MODE_ON_CONNECT] is False
