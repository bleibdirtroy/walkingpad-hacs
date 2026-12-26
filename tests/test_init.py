"""Tests für Setup/Unload der Integration und die Services."""

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.walkingpad.const import (
    DOMAIN,
    SERVICE_SET_SPEED,
    SERVICE_START,
    SERVICE_STOP,
)

from .conftest import FakeController


async def test_setup_entry(hass: HomeAssistant, mock_config_entry: MockConfigEntry):
    """Config-Entry wird erfolgreich eingerichtet."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.entry_id in hass.data[DOMAIN]
    coordinator = hass.data[DOMAIN][mock_config_entry.entry_id]
    assert coordinator._connected is True


async def test_services_registered(hass: HomeAssistant, mock_config_entry: MockConfigEntry):
    """Die Services start/stop/set_speed sind registriert."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    for service in (SERVICE_START, SERVICE_STOP, SERVICE_SET_SPEED):
        assert hass.services.has_service(DOMAIN, service)


async def test_unload_entry(hass: HomeAssistant, mock_config_entry: MockConfigEntry):
    """Unload entfernt den Coordinator aus hass.data."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.entry_id not in hass.data[DOMAIN]


async def test_setup_entry_loads_even_if_pad_offline(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
):
    """Ist das Pad nicht erreichbar, lädt der Entry trotzdem (Entities unavailable)."""
    FakeController.fail_on_run = True

    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.entry_id in hass.data[DOMAIN]
    coordinator = hass.data[DOMAIN][mock_config_entry.entry_id]
    assert coordinator._connected is False
    assert coordinator.last_update_success is False
