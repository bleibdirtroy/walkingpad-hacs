"""Tests für die Gesamt-Statistik-Logik im Coordinator (Persistenz über HA-Neustarts)."""

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.walkingpad.coordinator import WalkingPadCoordinator

from .conftest import TEST_ADDRESS, TEST_NAME, FakeController, make_status


async def _update(coordinator: WalkingPadCoordinator, status) -> dict:
    """Füttert den Coordinator mit einem gefälschten Gerätestatus."""
    coordinator.controller.last_status = status
    return await coordinator._async_update_data()


def _make_coordinator(hass, mode_on_connect: bool = True) -> WalkingPadCoordinator:
    """Erstellt einen Coordinator mit verbundenem Fake-Controller."""
    coordinator = WalkingPadCoordinator(
        hass, TEST_ADDRESS, TEST_NAME, mode_on_connect=mode_on_connect
    )
    coordinator.controller = FakeController()
    coordinator.controller.on_cur_status_received = coordinator._on_status
    coordinator._connected = True
    return coordinator


async def test_total_equals_session_on_first_run(hass):
    """Ohne Offset entspricht der Gesamt-Wert dem Session-Wert."""
    coordinator = _make_coordinator(hass)
    data = await _update(coordinator, make_status(steps=1000, dist=100))
    assert data["steps"] == 1000
    assert data["total_steps"] == 1000
    assert data["total_distance"] == 1.0  # dist=100 -> 1.0 km


async def test_device_reset_is_added_to_total(hass):
    """Wenn das Gerät zurückgesetzt wird, zählt die alte Session zum Gesamt-Wert."""
    coordinator = _make_coordinator(hass)
    await _update(coordinator, make_status(steps=3000, dist=300))
    # Gerät startet neu bei 0
    data = await _update(coordinator, make_status(steps=100, dist=10))
    assert data["steps"] == 100
    assert data["total_steps"] == 3100  # 3000 + 100
    assert data["total_distance"] == 3.1  # 3.0 + 0.1
    assert coordinator.total_steps_offset == 3000


async def test_stats_survive_coordinator_restart(hass):
    """BUGFIX: Nach einem HA-Neustart (neuer Coordinator) bleiben die Offsets erhalten."""
    coordinator = _make_coordinator(hass)
    await _update(coordinator, make_status(steps=3000, dist=300))
    await _update(coordinator, make_status(steps=100, dist=10))  # Reset -> offset=3000
    await coordinator._async_save_stats()

    # "HA-Neustart": neuer Coordinator, gleicher Store (gleiche Adresse)
    new_coordinator = _make_coordinator(hass)
    await new_coordinator._async_load_stats()

    assert new_coordinator.total_steps_offset == 3000
    assert new_coordinator.total_distance_offset == 3.0
    assert new_coordinator._last_device_steps == 100


async def test_no_double_counting_after_restart(hass):
    """BUGFIX: Nach Neustart darf die laufende Session NICHT doppelt gezählt werden."""
    coordinator = _make_coordinator(hass)
    await _update(coordinator, make_status(steps=3000, dist=300))
    await coordinator._async_save_stats()

    # "HA-Neustart" während das Band weiterläuft (steps steigt auf 3500)
    new_coordinator = _make_coordinator(hass)
    await new_coordinator._async_load_stats()
    data = await _update(new_coordinator, make_status(steps=3500, dist=350))

    assert data["total_steps"] == 3500  # NICHT 6500!
    assert new_coordinator.total_steps_offset == 0


async def test_reset_while_ha_was_down_is_detected(hass):
    """Geräte-Reset während HA aus war wird dank persistentem _last_device_steps erkannt."""
    coordinator = _make_coordinator(hass)
    await _update(coordinator, make_status(steps=5000, dist=500))
    await coordinator._async_save_stats()

    # "HA-Neustart"; das Gerät wurde in der Zwischenzeit neu gestartet (steps=50)
    new_coordinator = _make_coordinator(hass)
    await new_coordinator._async_load_stats()
    data = await _update(new_coordinator, make_status(steps=50, dist=5))

    assert data["total_steps"] == 5050  # 5000 + 50
    assert new_coordinator.total_steps_offset == 5000


async def test_store_roundtrip(hass):
    """Store speichert und lädt alle relevanten Werte."""
    coordinator = _make_coordinator(hass)
    await _update(coordinator, make_status(steps=1234, dist=56))
    await _update(coordinator, make_status(steps=10, dist=1))  # Reset
    await coordinator._async_save_stats()

    fresh = WalkingPadCoordinator(hass, TEST_ADDRESS, TEST_NAME)
    await fresh._async_load_stats()

    assert fresh.total_steps_offset == 1234
    assert fresh.total_distance_offset == 0.56
    assert fresh._last_device_steps == 10
    assert fresh._last_device_distance == 0.01


async def test_reconnect_backoff(hass):
    """Nach einem Fehlversuch wird nicht sofort erneut verbunden (Backoff)."""
    FakeController.fail_on_run = True

    coordinator = WalkingPadCoordinator(hass, TEST_ADDRESS, TEST_NAME)

    # Erster Versuch schlägt fehl
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator._connect_failures == 1

    # Direkter zweiter Versuch: Backoff aktiv -> kein neuer Verbindungsversuch
    with pytest.raises(UpdateFailed) as err:
        await coordinator._async_update_data()
    assert "Backoff" in str(err.value)
    assert coordinator._connect_failures == 1  # nicht erhöht -> kein neuer Versuch


async def test_old_controller_is_disconnected_on_reconnect(hass):
    """Bei einem Reconnect wird der alte Controller aufgeräumt."""
    coordinator = WalkingPadCoordinator(hass, TEST_ADDRESS, TEST_NAME)
    await coordinator._async_connect()
    old_controller = coordinator.controller

    # Verbindung als verloren markieren und neu verbinden
    coordinator._connected = False
    await coordinator._async_connect()

    assert ("disconnect",) in old_controller.calls
    assert coordinator.controller is not old_controller


async def test_mode_on_connect_disabled(hass):
    """Mit mode_on_connect=False wird kein Modus-Wechsel beim Connect ausgeführt."""
    coordinator = WalkingPadCoordinator(
        hass, TEST_ADDRESS, TEST_NAME, mode_on_connect=False
    )
    await coordinator._async_connect()

    assert coordinator._connected is True
    calls = coordinator.controller.calls
    assert ("run", TEST_ADDRESS) in calls
    assert not any(c[0] == "switch_mode" for c in calls)


async def test_mode_on_connect_enabled_by_default(hass):
    """Standardmäßig wird beim Connect in den Manuell-Modus geschaltet."""
    coordinator = WalkingPadCoordinator(hass, TEST_ADDRESS, TEST_NAME)
    await coordinator._async_connect()

    assert coordinator._connected is True
    calls = coordinator.controller.calls
    assert ("switch_mode", 1) in calls  # MODE_MANUAL = 1


async def test_status_timeout_raises_update_failed(hass, monkeypatch):
    """Antwortet das Gerät nicht, schlägt das Update fehl (statt ewig zu warten)."""
    import custom_components.walkingpad.coordinator as coordinator_mod

    monkeypatch.setattr(coordinator_mod, "STATUS_TIMEOUT", 0.05)
    FakeController.respond_to_stats = False

    coordinator = _make_coordinator(hass)
    with pytest.raises(UpdateFailed):
        await _update(coordinator, make_status(steps=100))


async def test_daily_values_are_calculated(hass):
    """Tages-Werte werden im Coordinator berechnet (Startwert = Gesamt beim ersten Update)."""
    coordinator = _make_coordinator(hass)
    # Erster Kontakt (wie beim Setup): Startwert wird auf den Gesamt-Wert gesetzt
    data = await _update(coordinator, make_status(steps=0, dist=0))
    assert data["daily_steps"] == 0

    data = await _update(coordinator, make_status(steps=500, dist=50))
    assert data["daily_steps"] == 500
    assert data["daily_distance"] == 0.5

    data = await _update(coordinator, make_status(steps=800, dist=80))
    assert data["daily_steps"] == 800
    assert data["total_steps"] == 800


async def test_daily_reset_on_new_day(hass, monkeypatch):
    """Bei Tageswechsel wird der Startwert auf den aktuellen Gesamt-Wert gesetzt."""
    import custom_components.walkingpad.coordinator as coordinator_mod
    from datetime import date as real_date

    coordinator = _make_coordinator(hass)
    await _update(coordinator, make_status(steps=500, dist=50))

    # Simuliere den nächsten Tag
    class FakeDate:
        @classmethod
        def today(cls):
            return real_date(2100, 1, 2)

    monkeypatch.setattr(coordinator_mod, "date", FakeDate)

    data = await _update(coordinator, make_status(steps=800, dist=80))
    # Neuer Tag: Startwert = 800 -> daily = 0 (nicht 800!)
    assert data["daily_steps"] == 0
    assert data["total_steps"] == 800

    data = await _update(coordinator, make_status(steps=900, dist=90))
    assert data["daily_steps"] == 100  # 900 - 800


async def test_daily_start_survives_restart(hass):
    """Tages-Startwert wird persistent gespeichert und nach Neustart geladen."""
    coordinator = _make_coordinator(hass)
    await _update(coordinator, make_status(steps=500, dist=50))
    await coordinator._async_save_stats()

    new_coordinator = _make_coordinator(hass)
    await new_coordinator._async_load_stats()
    data = await _update(new_coordinator, make_status(steps=800, dist=80))

    # Startwert 500 wurde geladen -> heute = 800 - 500 = 300
    assert data["daily_steps"] == 300
    assert new_coordinator._daily_start_steps == 500


async def test_update_interval_adapts_to_running_state(hass):
    """Poll-Intervall ist aktivitaetsabhaengig: 1s beim Laufen, 5s im Leerlauf."""
    from datetime import timedelta

    from custom_components.walkingpad.const import (
        UPDATE_INTERVAL_IDLE,
        UPDATE_INTERVAL_RUNNING,
    )

    coordinator = _make_coordinator(hass)
    # Start immer im Leerlauf-Intervall
    assert coordinator.update_interval == timedelta(seconds=UPDATE_INTERVAL_IDLE)

    # Band laeuft -> schnelles Intervall
    await _update(coordinator, make_status(belt_state=1, speed=30))
    assert coordinator.update_interval == timedelta(seconds=UPDATE_INTERVAL_RUNNING)

    # Wieder Leerlauf -> langsames Intervall
    await _update(coordinator, make_status(belt_state=0, speed=0))
    assert coordinator.update_interval == timedelta(seconds=UPDATE_INTERVAL_IDLE)

    # Speed > 0 zaehlt auch als "laeuft" (belt_state hinkt manchmal hinterher)
    await _update(coordinator, make_status(belt_state=0, speed=20))
    assert coordinator.update_interval == timedelta(seconds=UPDATE_INTERVAL_RUNNING)


async def test_async_send_enforces_command_spacing(hass, monkeypatch):
    """_async_send erzwingt den Mindestabstand zwischen BLE-Schreibzugriffen."""
    import asyncio

    from custom_components.walkingpad.const import COMMAND_SPACING

    sleeps = []

    async def recording_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", recording_sleep)

    coordinator = _make_coordinator(hass)

    # Erster Schreibzugriff (kein vorheriger) -> kein Warten nötig
    async with coordinator._lock:
        await coordinator._async_send("start_belt")
    assert not sleeps
    assert ("start_belt",) in coordinator.controller.calls
    assert coordinator._last_write > 0

    # Direkt darauf ein zweiter Befehl -> Restzeit bis COMMAND_SPACING abwarten
    async with coordinator._lock:
        await coordinator._async_send("stop_belt")
    assert len(sleeps) == 1
    assert 0 < sleeps[0] <= COMMAND_SPACING
    assert ("stop_belt",) in coordinator.controller.calls
