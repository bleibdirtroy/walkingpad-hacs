"""Tests für die Sensoren (Session, Heute, Gesamt) inkl. Persistenz über Reload."""

import pytest
from homeassistant.const import CONF_ADDRESS, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.walkingpad.const import DOMAIN

from .conftest import TEST_ADDRESS, TEST_NAME, FakeController, make_status


async def _setup_integration(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _entity_id(hass: HomeAssistant, entry: MockConfigEntry, unique_id_suffix: str) -> str:
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_{unique_id_suffix}"
    )
    assert entity_id is not None, f"Sensor mit unique_id *_{unique_id_suffix} nicht gefunden"
    return entity_id


async def _set_device_status(hass: HomeAssistant, status) -> None:
    """Ändert den Gerätestatus und aktualisiert den Coordinator.

    Setzt auch das Klassenattribut, damit ein neuer Controller nach einem
    simulierten Neustart denselben Stand meldet (wie das echte Gerät).
    """
    FakeController.last_status = status
    coordinator = hass.data[DOMAIN][list(hass.data[DOMAIN].keys())[0]]
    coordinator.controller.last_status = status
    await coordinator.async_refresh()
    await hass.async_block_till_done()


async def test_all_sensors_created(hass: HomeAssistant, mock_config_entry):
    """Beim Setup werden alle 9 Sensoren angelegt."""
    await _setup_integration(hass, mock_config_entry)
    for suffix in (
        "speed", "steps", "distance", "time", "status",
        "daily_steps", "daily_distance", "total_steps", "total_distance",
    ):
        _entity_id(hass, mock_config_entry, suffix)


async def test_session_and_total_sensors(hass: HomeAssistant, mock_config_entry):
    """Session- und Gesamt-Sensoren zeigen die richtigen Werte."""
    await _setup_integration(hass, mock_config_entry)
    await _set_device_status(hass, make_status(steps=1000, dist=100, speed=35))

    steps = hass.states.get(_entity_id(hass, mock_config_entry, "steps"))
    total = hass.states.get(_entity_id(hass, mock_config_entry, "total_steps"))
    dist = hass.states.get(_entity_id(hass, mock_config_entry, "total_distance"))
    speed = hass.states.get(_entity_id(hass, mock_config_entry, "speed"))

    assert steps.state == "1000"
    assert total.state == "1000"  # erster Lauf: Gesamt == Session
    assert dist.state == "1.0"
    assert speed.state == "3.5"  # speed=35 -> 3.5 km/h


async def test_total_survives_reload(hass: HomeAssistant, mock_config_entry):
    """BUGFIX: 'Gesamt'-Sensoren werden nach HA-Neustart (Reload) nicht zurückgesetzt."""
    await _setup_integration(hass, mock_config_entry)
    await _set_device_status(hass, make_status(steps=3000, dist=300))
    await _set_device_status(hass, make_status(steps=100, dist=10))  # Geräte-Reset

    total_id = _entity_id(hass, mock_config_entry, "total_steps")
    assert hass.states.get(total_id).state == "3100"

    # "HA-Neustart": Config-Entry entladen und neu laden
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    # Realistisch: das Gerät behält seinen Stand (100) über den Reconnect bei
    await _set_device_status(hass, make_status(steps=100, dist=10))
    assert hass.states.get(total_id).state == "3100"  # Offset überlebt den Neustart

    # Gerät läuft weiter mit 200 Schritten
    await _set_device_status(hass, make_status(steps=200, dist=20))

    total = hass.states.get(total_id)
    assert total.state == "3200"  # 3000 (offset) + 200 - war früher nach Neustart weg!


async def test_daily_sensor_resets_and_survives_reload(hass: HomeAssistant, mock_config_entry):
    """'Heute'-Sensor zählt ab Tagesbeginn und behält den Startwert nach Reload."""
    await _setup_integration(hass, mock_config_entry)
    await _set_device_status(hass, make_status(steps=500, dist=50))

    daily_id = _entity_id(hass, mock_config_entry, "daily_steps")
    assert hass.states.get(daily_id).state == "500"

    # Reload am selben Tag
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    # Gerät meldet nach Reconnect weiterhin 500, dann läuft es auf 800 hoch
    await _set_device_status(hass, make_status(steps=500, dist=50))
    assert hass.states.get(daily_id).state == "500"
    await _set_device_status(hass, make_status(steps=800, dist=80))

    # Heute: 800 (nicht 0 oder der volle Gesamtwert nach falschem Reset)
    assert hass.states.get(daily_id).state == "800"


async def test_status_sensor(hass: HomeAssistant, mock_config_entry):
    """Status-Sensor bildet belt_state korrekt ab."""
    await _setup_integration(hass, mock_config_entry)
    status_id = _entity_id(hass, mock_config_entry, "status")

    await _set_device_status(hass, make_status(belt_state=1, speed=30))
    assert hass.states.get(status_id).state == "Läuft"

    await _set_device_status(hass, make_status(belt_state=2))
    assert hass.states.get(status_id).state == "Pause"
