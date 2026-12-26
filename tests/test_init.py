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


async def test_services_removed_after_last_unload(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
):
    """Nach dem Unload des letzten Entries werden die Services entfernt."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    for service in (SERVICE_START, SERVICE_STOP, SERVICE_SET_SPEED):
        assert not hass.services.has_service(DOMAIN, service)


async def test_service_start_calls_controller(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
):
    """Der Service walkingpad.start startet das Band am Controller."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][mock_config_entry.entry_id]
    await hass.services.async_call(DOMAIN, SERVICE_START, {}, blocking=True)
    await hass.async_block_till_done()

    assert ("start_belt",) in coordinator.controller.calls


async def test_service_set_speed_calls_controller(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
):
    """Der Service walkingpad.set_speed setzt die Geschwindigkeit am Controller."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][mock_config_entry.entry_id]
    await hass.services.async_call(
        DOMAIN, SERVICE_SET_SPEED, {"speed": 3.5}, blocking=True
    )
    await hass.async_block_till_done()

    assert ("change_speed", 35) in coordinator.controller.calls


async def test_service_compat_old_helper_signature(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, monkeypatch
):
    """HA < 2025.12: alte Helper-Signatur (mit hass-Argument) wird unterstützt."""
    import custom_components.walkingpad as wp_init

    async def old_style_signature(hass, call, expand_group=True):
        """Simuliert die alte Signatur: Aufruf mit nur einem Argument -> TypeError."""
        return set()

    monkeypatch.setattr(wp_init, "async_extract_config_entry_ids", old_style_signature)

    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][mock_config_entry.entry_id]
    await hass.services.async_call(DOMAIN, SERVICE_START, {}, blocking=True)
    await hass.async_block_till_done()

    # Fallback auf alte Signatur hat gegriffen, Service lief durch
    assert ("start_belt",) in coordinator.controller.calls


async def test_unload_does_not_stop_belt(hass: HomeAssistant, mock_config_entry: MockConfigEntry):
    """Beim Unload/HA-Neustart läuft das Band bewusst weiter (nur Disconnect)."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][mock_config_entry.entry_id]
    controller = coordinator.controller

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert ("stop_belt",) not in controller.calls
    assert ("disconnect",) in controller.calls
