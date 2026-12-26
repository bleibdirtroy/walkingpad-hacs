"""WalkingPad Integration für Home Assistant."""

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, CONF_NAME, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_extract_config_entry_ids

from .const import (
    ATTR_SPEED,
    CONF_MODE_ON_CONNECT,
    DOMAIN,
    SERVICE_SET_SPEED,
    SERVICE_START,
    SERVICE_STOP,
)
from .coordinator import WalkingPadCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.SENSOR,
    Platform.NUMBER,
    Platform.BUTTON,
]

CONFIG_SCHEMA = vol.Schema({DOMAIN: vol.Schema({})}, extra=vol.ALLOW_EXTRA)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Setzt die WalkingPad Integration ein."""
    address = entry.data[CONF_ADDRESS]
    name = entry.data.get(CONF_NAME, "WalkingPad")
    mode_on_connect = entry.options.get(CONF_MODE_ON_CONNECT, True)

    coordinator = WalkingPadCoordinator(hass, address, name, mode_on_connect)
    # Gespeicherte Statistik explizit laden – unabhängig davon, ob die
    # HA-Version den _async_setup-Hook des DataUpdateCoordinator kennt.
    await coordinator._async_load_stats()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # Entry auch dann laden, wenn das Pad gerade nicht erreichbar ist:
    # die Entities sind dann "unavailable" und der Coordinator verbindet
    # im Hintergrund (mit Backoff) nach, sobald das Pad in Reichweite ist.
    await coordinator.async_refresh()

    # Services registrieren (nur einmal, auch bei mehreren Entries)
    _async_register_services(hass)

    # Plattformen laden
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Bei Options-Änderungen neu laden
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Lädt den Entry nach Options-Änderungen neu."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Entlädt die Integration sauber."""
    coordinator: WalkingPadCoordinator = hass.data[DOMAIN][entry.entry_id]

    # Verbindung trennen
    await coordinator.async_disconnect()

    # Plattformen entladen
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
        # Services entfernen, wenn kein Entry mehr existiert
        if not hass.data[DOMAIN]:
            _async_unregister_services(hass)

    return unload_ok


async def _async_extract_entry_ids(
    hass: HomeAssistant, call: ServiceCall
) -> set[str]:
    """Löst Service-Targets versionskompatibel zu Config-Entry-IDs auf.

    Die Signatur von `async_extract_config_entry_ids` wurde in HA 2025.12
    geändert (das `hass`-Argument entfiel, in 2026.10 wurde es entfernt).
    Wir versuchen zuerst die neue Signatur und fallen bei altem HA auf die
    alte zurück – so läuft die Integration auf alten wie neuen Versionen.
    """
    try:
        return await async_extract_config_entry_ids(call)
    except TypeError:
        return await async_extract_config_entry_ids(hass, call)


async def _get_target_coordinators(
    hass: HomeAssistant, call: ServiceCall
) -> list[WalkingPadCoordinator]:
    """Ermittelt die Koordinatoren, auf die ein Service-Aufruf zielt.

    Ohne Target (z. B. direkter Service-Aufruf in Automationen) werden
    alle konfigurierten WalkingPads angesprochen (bisheriges Verhalten).
    """
    entry_ids = await _async_extract_entry_ids(hass, call)
    coordinators = [
        coordinator
        for entry_id, coordinator in hass.data[DOMAIN].items()
        if not entry_ids or entry_id in entry_ids
    ]
    return list(coordinators)


def _async_register_services(hass: HomeAssistant) -> None:
    """Registriert die Services (einmalig pro Domain)."""
    if hass.services.has_service(DOMAIN, SERVICE_START):
        return

    async def handle_start(call: ServiceCall) -> None:
        """Startet das Band."""
        for coordinator in await _get_target_coordinators(hass, call):
            await coordinator.async_start_belt()

    async def handle_stop(call: ServiceCall) -> None:
        """Stoppt das Band."""
        for coordinator in await _get_target_coordinators(hass, call):
            await coordinator.async_stop_belt()

    async def handle_set_speed(call: ServiceCall) -> None:
        """Setzt die Geschwindigkeit."""
        speed = call.data[ATTR_SPEED]
        for coordinator in await _get_target_coordinators(hass, call):
            await coordinator.async_set_speed(speed)

    hass.services.async_register(DOMAIN, SERVICE_START, handle_start)
    hass.services.async_register(DOMAIN, SERVICE_STOP, handle_stop)
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_SPEED,
        handle_set_speed,
        schema=vol.Schema({vol.Required(ATTR_SPEED): vol.Coerce(float)}),
    )


def _async_unregister_services(hass: HomeAssistant) -> None:
    """Entfernt die Services, wenn der letzte Entry entladen wurde."""
    for service in (SERVICE_START, SERVICE_STOP, SERVICE_SET_SPEED):
        if hass.services.has_service(DOMAIN, service):
            hass.services.async_remove(DOMAIN, service)
