"""Sensoren für WalkingPad."""

import logging
from datetime import date

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    UnitOfLength,
    UnitOfTime,
    UnitOfSpeed,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import WalkingPadCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Setzt die Sensoren ein."""
    coordinator: WalkingPadCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities = [
        # Aktuelle Session (echte Werte vom Gerät)
        WalkingPadSpeedSensor(coordinator, entry),
        WalkingPadStepsSensor(coordinator, entry),
        WalkingPadDistanceSensor(coordinator, entry),
        WalkingPadTimeSensor(coordinator, entry),
        WalkingPadStatusSensor(coordinator, entry),
        # Tägliche Statistik (Reset um Mitternacht)
        WalkingPadDailyStepsSensor(coordinator, entry),
        WalkingPadDailyDistanceSensor(coordinator, entry),
        # Gesamt-Statistik (persistent über Neustarts)
        WalkingPadTotalStepsSensor(coordinator, entry),
        WalkingPadTotalDistanceSensor(coordinator, entry),
    ]

    async_add_entities(entities)


def _device_info(entry: ConfigEntry) -> DeviceInfo:
    """Erstellt die Device Info."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.data.get("name", "WalkingPad"),
        manufacturer="KingSmith",
        model="WalkingPad",
        sw_version="1.0",
    )


class WalkingPadSensorBase(CoordinatorEntity, SensorEntity):
    """Basisklasse für WalkingPad Sensoren."""

    def __init__(
        self,
        coordinator: WalkingPadCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialisiert den Sensor."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_device_info = _device_info(entry)

    @property
    def available(self) -> bool:
        """Nur verfügbar, wenn das letzte Update erfolgreich war und Daten vorliegen."""
        return super().available and self.coordinator.data is not None


# ═══════════════════════════════════════════════════════════════════════
# Aktuelle Session Sensoren (vom Gerät, werden bei Neustart zurückgesetzt)
# ═══════════════════════════════════════════════════════════════════════

class WalkingPadSpeedSensor(WalkingPadSensorBase):
    """Aktuelle Geschwindigkeit."""

    _attr_name = "Geschwindigkeit"
    _attr_device_class = SensorDeviceClass.SPEED
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_icon = "mdi:speedometer"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_speed"

    @property
    def native_value(self) -> float | None:
        """Aktuelle Geschwindigkeit in km/h."""
        if self.coordinator.data:
            return round(self.coordinator.data.get("speed", 0), 1)
        return None


class WalkingPadStepsSensor(WalkingPadSensorBase):
    """Schritte in der aktuellen Session."""

    _attr_name = "Schritte (Session)"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "Schritte"
    _attr_icon = "mdi:shoe-print"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_steps"

    @property
    def native_value(self) -> int | None:
        """Aktuelle Schrittzahl der Session."""
        if self.coordinator.data:
            return int(self.coordinator.data.get("steps", 0))
        return None


class WalkingPadDistanceSensor(WalkingPadSensorBase):
    """Distanz in der aktuellen Session."""

    _attr_name = "Distanz (Session)"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfLength.KILOMETERS
    _attr_icon = "mdi:map-marker-distance"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_distance"

    @property
    def native_value(self) -> float | None:
        """Aktuelle Distanz der Session in km."""
        if self.coordinator.data:
            return round(self.coordinator.data.get("distance", 0), 2)
        return None


class WalkingPadTimeSensor(WalkingPadSensorBase):
    """Aktive Zeit der Session."""

    _attr_name = "Zeit (Session)"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_icon = "mdi:timer-outline"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_time"

    @property
    def native_value(self) -> int | None:
        """Aktive Zeit in Sekunden."""
        if self.coordinator.data:
            return int(self.coordinator.data.get("time", 0))
        return None


class WalkingPadStatusSensor(WalkingPadSensorBase):
    """Status des Bands."""

    _attr_name = "Status"
    _attr_icon = "mdi:information-outline"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_status"

    @property
    def native_value(self) -> str | None:
        """Aktueller Status."""
        if not self.coordinator.data:
            return None
        belt_state = self.coordinator.data.get("belt_state", 0)
        is_running = self.coordinator.data.get("is_running", False)
        speed = self.coordinator.data.get("speed", 0)

        states = {
            0: "Bereit",
            1: "Läuft",
            2: "Pause",
            3: "Stop",
        }
        # Fallback: Wenn speed > 0 aber belt_state nicht 1, trotzdem "Läuft"
        if is_running and belt_state != 1:
            return "Läuft"
        return states.get(belt_state, "Unbekannt")

    @property
    def icon(self) -> str:
        """Dynamisches Icon."""
        if not self.coordinator.data:
            return "mdi:help-circle-outline"
        is_running = self.coordinator.data.get("is_running", False)
        belt_state = self.coordinator.data.get("belt_state", 0)

        if is_running or belt_state == 1:
            return "mdi:run-fast"
        icons = {
            0: "mdi:power-standby",
            2: "mdi:pause-circle-outline",
            3: "mdi:stop-circle-outline",
        }
        return icons.get(belt_state, "mdi:help-circle-outline")


# ═══════════════════════════════════════════════════════════════════════
# Gesamt-Statistik Sensoren (persistent über Neustarts via Coordinator-Store)
# ═══════════════════════════════════════════════════════════════════════

class WalkingPadTotalStepsSensor(WalkingPadSensorBase):
    """Schritte GESAMT (persistent über Neustarts, berechnet im Coordinator)."""

    _attr_name = "Schritte (Gesamt)"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "Schritte"
    _attr_icon = "mdi:shoe-print"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_total_steps"

    @property
    def native_value(self) -> int | None:
        """Gesamte Schrittzahl."""
        if self.coordinator.data:
            return int(self.coordinator.data.get("total_steps", 0))
        return None


class WalkingPadTotalDistanceSensor(WalkingPadSensorBase):
    """Distanz GESAMT in km (persistent über Neustarts, berechnet im Coordinator)."""

    _attr_name = "Distanz (Gesamt)"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfLength.KILOMETERS
    _attr_icon = "mdi:map-marker-distance"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_total_distance"

    @property
    def native_value(self) -> float | None:
        """Gesamte Distanz in km."""
        if self.coordinator.data:
            return round(float(self.coordinator.data.get("total_distance", 0)), 2)
        return None


# ═══════════════════════════════════════════════════════════════════════
# Tägliche Sensoren (Reset um Mitternacht / täglich)
# ═══════════════════════════════════════════════════════════════════════

class WalkingPadDailySensorBase(CoordinatorEntity, RestoreEntity, SensorEntity):
    """Basisklasse für tägliche Sensoren (Reset um Mitternacht)."""

    def __init__(
        self,
        coordinator: WalkingPadCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialisiert den täglichen Sensor."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_device_info = _device_info(entry)
        self._daily_date: str | None = None  # "YYYY-MM-DD"
        self._daily_start_value: float = 0.0  # Gesamt-Wert am Tagesbeginn

    async def async_added_to_hass(self) -> None:
        """Wird aufgerufen wenn die Entity zu HA hinzugefügt wird."""
        await super().async_added_to_hass()
        # Gespeicherten Tages-Startwert wiederherstellen (nur wenn gleicher Tag)
        if (last_state := await self.async_get_last_state()) is not None:
            saved_date = last_state.attributes.get("date")
            if saved_date == date.today().isoformat():
                try:
                    self._daily_date = saved_date
                    self._daily_start_value = float(
                        last_state.attributes.get("start_value", 0.0)
                    )
                    _LOGGER.info(
                        "%s: Tages-Startwert wiederhergestellt: %s",
                        self.entity_id, self._daily_start_value,
                    )
                except (ValueError, TypeError):
                    _LOGGER.warning("%s: Konnte Startwert nicht wiederherstellen",
                                    self.entity_id)

    @property
    def extra_state_attributes(self) -> dict:
        """Speichert Datum + Startwert persistent als State-Attribute."""
        return {
            "date": self._daily_date,
            "start_value": self._daily_start_value,
        }

    def _calculate_daily(self, total_value: float) -> float:
        """
        Berechnet den täglichen Wert.
        Reset um Mitternacht: Wenn neuer Tag, Startwert = aktueller Gesamt-Wert.
        """
        today = date.today().isoformat()

        # Erster Aufruf oder neuer Tag?
        if self._daily_date != today:
            # Neuer Tag - Startwert auf aktuellen Gesamt-Wert setzen
            self._daily_start_value = total_value
            self._daily_date = today
            _LOGGER.info("%s: Neuer Tag erkannt, Startwert: %s", self.entity_id, total_value)

        daily_value = total_value - self._daily_start_value
        # Nie negativ werden lassen
        return max(0, daily_value)


class WalkingPadDailyStepsSensor(WalkingPadDailySensorBase):
    """Schritte HEUTE (Reset um Mitternacht)."""

    _attr_name = "Schritte (Heute)"
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "Schritte"
    _attr_icon = "mdi:shoe-print"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_daily_steps"

    @property
    def native_value(self) -> int | None:
        """Schritte heute."""
        if self.coordinator.data:
            total_steps = float(self.coordinator.data.get("total_steps", 0))
            return int(self._calculate_daily(total_steps))
        return None


class WalkingPadDailyDistanceSensor(WalkingPadDailySensorBase):
    """Distanz HEUTE in km (Reset um Mitternacht)."""

    _attr_name = "Distanz (Heute)"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfLength.KILOMETERS
    _attr_icon = "mdi:map-marker-distance"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_daily_distance"

    @property
    def native_value(self) -> float | None:
        """Distanz heute in km."""
        if self.coordinator.data:
            total_distance = float(self.coordinator.data.get("total_distance", 0))
            return round(self._calculate_daily(total_distance), 2)
        return None



