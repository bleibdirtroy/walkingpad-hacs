"""Gemeinsame Basis-Entity für WalkingPad."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import WalkingPadCoordinator


class WalkingPadEntity(CoordinatorEntity):
    """Basisklasse mit Device Info und einheitlichem Verfügbarkeits-Status."""

    def __init__(
        self,
        coordinator: WalkingPadCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialisiert die Entity."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.data.get("name", "WalkingPad"),
            manufacturer="KingSmith",
            model="WalkingPad",
            sw_version="1.0",
        )

    @property
    def available(self) -> bool:
        """Nur verfügbar, wenn das letzte Update erfolgreich war und Daten vorliegen."""
        return super().available and self.coordinator.data is not None
