"""DataUpdateCoordinator für WalkingPad."""

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any

from bleak import BleakScanner
from bleak.exc import BleakError
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from ph4_walkingpad.pad import Controller, WalkingPad, WalkingPadCurStatus

from .const import DOMAIN, RECONNECT_BACKOFF, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1

# Belt States vom WalkingPad
BELT_STATE_STANDBY = 0
BELT_STATE_RUNNING = 1
BELT_STATE_PAUSED = 2
BELT_STATE_STOPPED = 3


class WalkingPadCoordinator(DataUpdateCoordinator):
    """Koordiniert die Bluetooth-Verbindung zum WalkingPad."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        name: str,
    ) -> None:
        """Initialisiert den Coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{name}",
            update_interval=timedelta(seconds=UPDATE_INTERVAL),
        )
        self.address = address
        self.device_name = name
        self.controller: Controller | None = None
        self._connected = False
        self._lock = asyncio.Lock()
        self._last_status: WalkingPadCurStatus | None = None

        # Reconnect-Backoff
        self._connect_failures = 0
        self._last_connect_attempt: float | None = None

        # Persistent über HA-Neustarts (geschrieben in .storage/)
        self._store: Store = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_stats_{address}"
        )
        # Für Gesamt-Statistik: letzte Werte vom Gerät
        self._last_device_steps: int | None = None
        self._last_device_distance: float | None = None
        # Akkumulierte Werte (bei Geräte-Reset hochgezählt)
        self.total_steps_offset: int = 0
        self.total_distance_offset: float = 0.0

    async def _async_load_stats(self) -> None:
        """Lädt die persistente Gesamt-Statistik aus dem Storage."""
        data = await self._store.async_load()
        if data is None:
            _LOGGER.info("Keine gespeicherte Statistik gefunden, starte bei 0")
            return
        self.total_steps_offset = int(data.get("total_steps_offset", 0))
        self.total_distance_offset = float(data.get("total_distance_offset", 0.0))
        self._last_device_steps = data.get("last_device_steps")
        self._last_device_distance = data.get("last_device_distance")
        _LOGGER.info(
            "Statistik wiederhergestellt: offset=%s Schritte, %.2f km",
            self.total_steps_offset,
            self.total_distance_offset,
        )

    async def _async_save_stats(self) -> None:
        """Speichert die Gesamt-Statistik persistent."""
        await self._store.async_save(
            {
                "total_steps_offset": self.total_steps_offset,
                "total_distance_offset": self.total_distance_offset,
                "last_device_steps": self._last_device_steps,
                "last_device_distance": self._last_device_distance,
            }
        )

    def _reconnect_backoff_active(self) -> bool:
        """Prüft, ob nach Fehlversuchen noch Backoff-Zeit läuft."""
        if self._connect_failures == 0 or self._last_connect_attempt is None:
            return False
        delay = RECONNECT_BACKOFF[
            min(self._connect_failures - 1, len(RECONNECT_BACKOFF) - 1)
        ]
        return (time.monotonic() - self._last_connect_attempt) < delay

    async def _async_connect(self) -> bool:
        """Verbindet mit dem WalkingPad (unter dem Lock, räumt alten Controller auf)."""
        async with self._lock:
            # Doppelte Prüfung: ein paralleler Task könnte schon verbunden haben
            if self._connected and self.controller is not None:
                return True

            self._connect_failures += 1
            self._last_connect_attempt = time.monotonic()

            # Alten Controller sauber aufräumen (verhindert Connection-Leaks)
            if self.controller is not None:
                try:
                    await self.controller.disconnect()
                except Exception as err:
                    _LOGGER.debug("Alter Controller nicht trennbar: %s", err)
                self.controller = None

            controller = Controller()
            try:
                await controller.run(self.address)
                controller.on_cur_status_received = self._on_status
                await controller.switch_mode(WalkingPad.MODE_MANUAL)
                await asyncio.sleep(0.5)
            except Exception as err:
                _LOGGER.error("Verbindungsfehler: %s", err)
                try:
                    await controller.disconnect()
                except Exception:
                    pass
                self._connected = False
                return False

            self.controller = controller
            self._connected = True
            self._connect_failures = 0
            _LOGGER.info("Verbunden mit WalkingPad: %s (%s)", self.device_name, self.address)
            return True

    def _on_status(self, sender, status: WalkingPadCurStatus) -> None:
        """Callback für Status-Updates vom Gerät (läuft im BLE-Thread).

        Reicht das Update nur thread-sicher an den HA-Event-Loop weiter,
        statt den State direkt aus dem BLE-Thread zu verändern.
        """
        self.hass.loop.call_soon_threadsafe(self._handle_status, status)

    @callback
    def _handle_status(self, status: WalkingPadCurStatus) -> None:
        """Verarbeitet einen Status-Update im Event-Loop."""
        self._last_status = status
        _LOGGER.debug(
            "Status empfangen: steps=%s dist=%s speed=%s belt_state=%s",
            status.steps, status.dist, status.speed, status.belt_state
        )

    async def _async_update_data(self) -> dict[str, Any]:
        """Holt aktuelle Daten vom WalkingPad."""
        if not self._connected or not self.controller:
            # Reconnect nur, wenn keine Backoff-Zeit läuft
            if self._reconnect_backoff_active():
                raise UpdateFailed(
                    "Reconnect-Backoff aktiv nach "
                    f"{self._connect_failures} Fehlversuchen"
                )
            # Versuche neu zu verbinden
            if not await self._async_connect():
                raise UpdateFailed("Keine Verbindung zum WalkingPad")

        try:
            # Alten Status merken für Vergleich
            old_status = self._last_status

            # Status explizit anfragen (unter dem Lock, damit sich Commands
            # und Polling nicht auf dem BLE-Bus überlappen)
            async with self._lock:
                await self.controller.ask_stats()
            # Länger warten damit die Antwort kommt (mindestens 1 Sekunde)
            await asyncio.sleep(1.0)

            # Aktuellen Status holen (vom Controller oder Callback)
            status = getattr(self.controller, "last_status", None) or self._last_status

            if status is None:
                raise UpdateFailed("Keine Status-Daten empfangen")

            # Prüfen ob sich was geändert hat
            if old_status and status.rtime == old_status.rtime:
                # Gleicher Status - trotzdem Daten zurückgeben
                _LOGGER.debug("Status unverändert")

            # Rohwerte vom Gerät
            device_steps = status.steps
            device_distance = status.dist / 100.0  # km
            device_speed = status.speed / 10.0  # km/h
            belt_state = status.belt_state

            # Gesamt-Statistik berechnen:
            # Wenn das Gerät neu gestartet wurde (Wert kleiner als vorher),
            # addieren wir den letzten Wert zum Offset
            stats_changed = False
            if self._last_device_steps is not None and device_steps < self._last_device_steps:
                # Gerät wurde zurückgesetzt - zur Gesamt-Statistik addieren
                self.total_steps_offset += self._last_device_steps
                _LOGGER.info("Schritt-Reset erkannt: +%s Schritte zur Gesamt-Statistik",
                            self._last_device_steps)
                stats_changed = True
            if self._last_device_distance is not None and device_distance < self._last_device_distance:
                # Distanz wurde zurückgesetzt
                self.total_distance_offset += self._last_device_distance
                _LOGGER.info("Distanz-Reset erkannt: +%.2f km zur Gesamt-Statistik",
                            self._last_device_distance)
                stats_changed = True

            self._last_device_steps = device_steps
            self._last_device_distance = device_distance

            # Nur speichern wenn sich was geändert hat (spart Schreibzugriffe)
            if stats_changed:
                await self._async_save_stats()

            # Gesamt-Werte berechnen
            total_steps = self.total_steps_offset + device_steps
            total_distance = round(self.total_distance_offset + device_distance, 2)

            # Daten zusammenstellen (nur echte Werte vom Gerät!)
            data = {
                # Aktuelle Session (vom Gerät)
                "speed": device_speed,
                "steps": device_steps,
                "distance": device_distance,
                "time": status.time,
                "belt_state": belt_state,
                "mode": status.manual_mode,
                # Status: läuft wenn belt_state == 1 ODER speed > 0
                "is_running": belt_state == BELT_STATE_RUNNING or device_speed > 0,
                # Gesamt-Werte (persistent über Neustarts)
                "total_steps": total_steps,
                "total_distance": total_distance,
                # Für Debugging
                "total_steps_offset": self.total_steps_offset,
                "total_distance_offset": self.total_distance_offset,
            }

            _LOGGER.debug(
                "Daten: steps=%s (gesamt=%s) dist=%.2f (gesamt=%.2f) speed=%.1f running=%s",
                device_steps, total_steps, device_distance, total_distance,
                device_speed, data["is_running"]
            )

            self._connected = True
            return data

        except Exception as err:
            _LOGGER.error("Fehler beim Abrufen der Daten: %s", err)
            self._connected = False
            raise UpdateFailed(f"Fehler: {err}") from err

    async def async_start_belt(self) -> None:
        """Startet das Band."""
        if not self.controller or not self._connected:
            raise RuntimeError("Nicht verbunden")
        async with self._lock:
            await self.controller.start_belt()
        await asyncio.sleep(0.5)
        await self.async_request_refresh()

    async def async_stop_belt(self) -> None:
        """Stoppt das Band."""
        if not self.controller or not self._connected:
            raise RuntimeError("Nicht verbunden")
        async with self._lock:
            await self.controller.stop_belt()
        await asyncio.sleep(0.5)
        await self.async_request_refresh()

    async def async_set_speed(self, speed_kmh: float) -> None:
        """Setzt die Geschwindigkeit in km/h."""
        if not self.controller or not self._connected:
            raise RuntimeError("Nicht verbunden")
        # Auf 0.5 Schritte runden
        speed_kmh = round(speed_kmh * 2) / 2
        speed_kmh = max(0.5, min(6.0, speed_kmh))
        async with self._lock:
            await self.controller.change_speed(int(speed_kmh * 10))
        await asyncio.sleep(0.3)
        await self.async_request_refresh()

    async def async_switch_mode(self, mode: int) -> None:
        """Wechselt den Modus (0=Auto, 1=Manuell, 2=Standby)."""
        if not self.controller or not self._connected:
            raise RuntimeError("Nicht verbunden")
        async with self._lock:
            await self.controller.switch_mode(mode)
        await asyncio.sleep(0.5)
        await self.async_request_refresh()

    async def async_disconnect(self) -> None:
        """Trennt die Verbindung sauber."""
        # Statistik final persistent speichern
        await self._async_save_stats()
        async with self._lock:
            if self.controller and self._connected:
                try:
                    await self.controller.stop_belt()
                    await asyncio.sleep(0.3)
                    await self.controller.disconnect()
                    _LOGGER.info("Verbindung getrennt")
                except Exception as err:
                    _LOGGER.warning("Fehler beim Trennen: %s", err)
            self._connected = False
