"""DataUpdateCoordinator für WalkingPad."""

import asyncio
import logging
import time
from datetime import date, timedelta
from typing import Any

from bleak.exc import BleakError
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from ph4_walkingpad.pad import Controller, WalkingPad, WalkingPadCurStatus

from .const import (
    COMMAND_SPACING,
    DOMAIN,
    RECONNECT_BACKOFF,
    SAVE_INTERVAL,
    STATUS_TIMEOUT,
    UPDATE_INTERVAL_IDLE,
    UPDATE_INTERVAL_RUNNING,
)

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
        mode_on_connect: bool = True,
    ) -> None:
        """Initialisiert den Coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{name}",
            # Start im Leerlauf-Intervall; das erste Update passt es
            # abhaengig vom Geraetestatus an (siehe Ende von _async_update_data)
            update_interval=timedelta(seconds=UPDATE_INTERVAL_IDLE),
        )
        self.address = address
        self.device_name = name
        self._mode_on_connect = mode_on_connect
        self.controller: Controller | None = None
        self._connected = False
        # Schützt alle Zugriffe auf den BLE-Controller (Commands + Polling)
        self._lock = asyncio.Lock()
        # Zeitpunkt des letzten BLE-Schreibzugriffs (für COMMAND_SPACING)
        self._last_write: float = 0.0
        self._last_status: WalkingPadCurStatus | None = None
        # Wird vom BLE-Callback (via Event-Loop) gesetzt, wenn Status-Daten eintreffen
        self._status_event = asyncio.Event()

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
        # Tages-Statistik (Reset um Mitternacht)
        self._daily_date: str | None = None
        self._daily_start_steps: int = 0
        self._daily_start_distance: float = 0.0
        # Debounced Speichern: Dirty-Flag + Zeitpunkt des letzten Saves
        self._dirty = False
        self._last_save_time = 0.0

    async def _async_load_stats(self) -> None:
        """Lädt die persistente Statistik aus dem Storage."""
        data = await self._store.async_load()
        if data is None:
            _LOGGER.info("Keine gespeicherte Statistik gefunden, starte bei 0")
            return
        self.total_steps_offset = int(data.get("total_steps_offset", 0))
        self.total_distance_offset = float(data.get("total_distance_offset", 0.0))
        self._last_device_steps = data.get("last_device_steps")
        self._last_device_distance = data.get("last_device_distance")
        self._daily_date = data.get("daily_date")
        self._daily_start_steps = int(data.get("daily_start_steps", 0))
        self._daily_start_distance = float(data.get("daily_start_distance", 0.0))
        _LOGGER.info(
            "Statistik wiederhergestellt: offset=%s Schritte, %.2f km",
            self.total_steps_offset,
            self.total_distance_offset,
        )

    async def _async_save_stats(self) -> None:
        """Speichert die Statistik persistent und resettet die Save-Debounce."""
        await self._store.async_save(
            {
                "total_steps_offset": self.total_steps_offset,
                "total_distance_offset": self.total_distance_offset,
                "last_device_steps": self._last_device_steps,
                "last_device_distance": self._last_device_distance,
                "daily_date": self._daily_date,
                "daily_start_steps": self._daily_start_steps,
                "daily_start_distance": self._daily_start_distance,
            }
        )
        self._last_save_time = time.monotonic()
        self._dirty = False

    def _reconnect_backoff_active(self) -> bool:
        """Prüft, ob nach Fehlversuchen noch Backoff-Zeit läuft."""
        if self._connect_failures == 0 or self._last_connect_attempt is None:
            return False
        delay = RECONNECT_BACKOFF[
            min(self._connect_failures - 1, len(RECONNECT_BACKOFF) - 1)
        ]
        return (time.monotonic() - self._last_connect_attempt) < delay

    async def _async_connect(self) -> bool:
        """Verbindet mit dem WalkingPad (mit Lock, räumt alten Controller auf)."""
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
                if self._mode_on_connect:
                    await controller.switch_mode(WalkingPad.MODE_MANUAL)
                    # Schreibzeitpunkt merken, damit der nächste Poll Abstand hält
                    self._last_write = time.monotonic()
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
            _LOGGER.info(
                "Verbunden mit WalkingPad: %s (%s)", self.device_name, self.address
            )
            return True

    def _on_status(self, sender, status: WalkingPadCurStatus) -> None:
        """Callback für Status-Updates vom Gerät (läuft im BLE-Thread).

        Reicht das Update nur thread-sicher an den HA-Event-Loop weiter.
        """
        self.hass.loop.call_soon_threadsafe(self._handle_status, status)

    @callback
    def _handle_status(self, status: WalkingPadCurStatus) -> None:
        """Verarbeitet einen Status-Update im Event-Loop."""
        self._last_status = status
        self._status_event.set()
        _LOGGER.debug(
            "Status empfangen: steps=%s dist=%s speed=%s belt_state=%s",
            status.steps, status.dist, status.speed, status.belt_state,
        )

    async def _async_update_data(self) -> dict[str, Any]:
        """Holt aktuelle Daten vom WalkingPad."""
        if not self._connected or self.controller is None:
            # Reconnect nur, wenn keine Backoff-Zeit läuft
            if self._reconnect_backoff_active():
                raise UpdateFailed(
                    "Reconnect-Backoff aktiv nach "
                    f"{self._connect_failures} Fehlversuchen"
                )
            if not await self._async_connect():
                raise UpdateFailed("Keine Verbindung zum WalkingPad")

        controller = self.controller
        if controller is None:
            raise UpdateFailed("Keine Verbindung zum WalkingPad")

        # Status explizit anfragen und auf die Antwort warten.
        # Das Event wird vom BLE-Callback gesetzt – statt fest zu schlafen
        # warten wir nur so lange, wie das Gerät wirklich braucht.
        self._status_event.clear()
        try:
            async with self._lock:
                await self._async_send("ask_stats")
        except (BleakError, TimeoutError) as err:
            # Verbindung ist vermutlich tot -> Reconnect beim nächsten Update
            self._connected = False
            raise UpdateFailed(f"BLE-Fehler beim Status-Abruf: {err}") from err
        except Exception as err:
            raise UpdateFailed(f"Fehler beim Status-Abruf: {err}") from err

        try:
            await asyncio.wait_for(self._status_event.wait(), timeout=STATUS_TIMEOUT)
        except TimeoutError as err:
            raise UpdateFailed("Keine Status-Daten empfangen (Timeout)") from err

        status = self._last_status
        if status is None:
            raise UpdateFailed("Keine Status-Daten empfangen")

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
            _LOGGER.info(
                "Schritt-Reset erkannt: +%s Schritte zur Gesamt-Statistik",
                self._last_device_steps,
            )
            stats_changed = True
        if (
            self._last_device_distance is not None
            and device_distance < self._last_device_distance
        ):
            # Distanz wurde zurückgesetzt
            self.total_distance_offset += self._last_device_distance
            _LOGGER.info(
                "Distanz-Reset erkannt: +%.2f km zur Gesamt-Statistik",
                self._last_device_distance,
            )
            stats_changed = True

        if (
            device_steps != self._last_device_steps
            or device_distance != self._last_device_distance
        ):
            self._dirty = True
        self._last_device_steps = device_steps
        self._last_device_distance = device_distance

        # Gesamt-Werte berechnen
        total_steps = self.total_steps_offset + device_steps
        total_distance = round(self.total_distance_offset + device_distance, 2)

        # Tages-Statistik (Reset um Mitternacht)
        today = date.today().isoformat()
        if self._daily_date != today:
            self._daily_date = today
            self._daily_start_steps = total_steps
            self._daily_start_distance = total_distance
            stats_changed = True
            _LOGGER.info(
                "Neuer Tag erkannt, Tages-Startwerte: %s Schritte, %.2f km",
                total_steps,
                total_distance,
            )
        daily_steps = max(0, total_steps - self._daily_start_steps)
        daily_distance = max(0.0, round(total_distance - self._daily_start_distance, 2))

        # Speichern: bei Reset/Tageswechsel sofort, sonst debounced (spart
        # Schreibzugriffe und verringert Datenverlust bei Abstürzen)
        if stats_changed or (
            self._dirty
            and time.monotonic() - self._last_save_time >= SAVE_INTERVAL
        ):
            await self._async_save_stats()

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
            # Tages-Werte (Reset um Mitternacht)
            "daily_steps": daily_steps,
            "daily_distance": daily_distance,
            # Für Debugging
            "total_steps_offset": self.total_steps_offset,
            "total_distance_offset": self.total_distance_offset,
        }

        _LOGGER.debug(
            "Daten: steps=%s (gesamt=%s, heute=%s) dist=%.2f (gesamt=%.2f) speed=%.1f running=%s",
            device_steps, total_steps, daily_steps, device_distance,
            total_distance, device_speed, data["is_running"],
        )

        # Poll-Intervall an den Status anpassen: schnell beim Laufen,
        # langsam im Leerlauf. Befehle refreshen unabhaengig davon sofort.
        self.update_interval = timedelta(
            seconds=UPDATE_INTERVAL_RUNNING if data["is_running"] else UPDATE_INTERVAL_IDLE
        )

        self._connected = True
        return data

    async def _async_send(self, func: str, *args: Any) -> Any:
        """Führt einen BLE-Schreibzugriff mit Mindestabstand aus.

        Der Lock muss vom Aufrufer gehalten sein. Erzwingt COMMAND_SPACING
        zwischen zwei Schreibzugriffen, damit das Pad keine Befehle
        verschluckt (die Abstandslogik der ph4-Library ist fehlerhaft).
        """
        wait = COMMAND_SPACING - (time.monotonic() - self._last_write)
        if wait > 0:
            await asyncio.sleep(wait)
        result = await getattr(self.controller, func)(*args)
        self._last_write = time.monotonic()
        return result

    async def _async_command(self, func: str, *args: Any) -> None:
        """Führt einen Controller-Befehl unter dem Lock aus."""
        try:
            async with self._lock:
                if not self._connected or self.controller is None:
                    raise RuntimeError("Nicht verbunden")
                await self._async_send(func, *args)
        except (BleakError, TimeoutError) as err:
            self._connected = False
            raise RuntimeError(f"BLE-Fehler: {err}") from err
        await self.async_request_refresh()

    async def async_start_belt(self) -> None:
        """Startet das Band."""
        await self._async_command("start_belt")

    async def async_stop_belt(self) -> None:
        """Stoppt das Band."""
        await self._async_command("stop_belt")

    async def async_set_speed(self, speed_kmh: float) -> None:
        """Setzt die Geschwindigkeit in km/h."""
        # Auf 0.5 Schritte runden und auf den gültigen Bereich begrenzen
        speed_kmh = round(speed_kmh * 2) / 2
        speed_kmh = max(0.5, min(6.0, speed_kmh))
        await self._async_command("change_speed", int(speed_kmh * 10))

    async def async_switch_mode(self, mode: int) -> None:
        """Wechselt den Modus (0=Auto, 1=Manuell, 2=Standby)."""
        await self._async_command("switch_mode", mode)

    async def async_disconnect(self) -> None:
        """Trennt die Verbindung sauber – das Band läuft dabei bewusst weiter.

        HA ausschalten/neustarten soll das Band nicht anhalten; die Schritte
        während der HA-Auszeit holt der Reconnect über die Session-Zähler
        des Geräts nach.
        """
        # Statistik final persistent speichern
        await self._async_save_stats()
        async with self._lock:
            if self.controller is not None and self._connected:
                try:
                    await self.controller.disconnect()
                    _LOGGER.info("Verbindung getrennt (Band läuft weiter)")
                except Exception as err:
                    _LOGGER.warning("Fehler beim Trennen: %s", err)
            self._connected = False
            self.controller = None
            # Zurueck auf Leerlauf-Intervall, bis das naechste Update den Status kennt
            self.update_interval = timedelta(seconds=UPDATE_INTERVAL_IDLE)
