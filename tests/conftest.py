"""Gemeinsame Fixtures für die WalkingPad Integration Tests."""

from unittest.mock import MagicMock, patch

import pytest
from bleak.exc import BleakError
from homeassistant.const import CONF_ADDRESS, CONF_NAME
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.walkingpad.const import DOMAIN

pytest_plugins = ["pytest_homeassistant_custom_component"]

TEST_ADDRESS = "AA:BB:CC:DD:EE:FF"
TEST_NAME = "WalkingPad"


def make_status(
    steps: int = 0,
    dist: int = 0,
    speed: int = 0,
    time: int = 0,
    belt_state: int = 0,
    manual_mode: int = 1,
    rtime: int = 0,
) -> MagicMock:
    """Erstellt einen gefälschten WalkingPadCurStatus."""
    status = MagicMock()
    status.steps = steps
    status.dist = dist  # wird im Coordinator durch 100 geteilt
    status.speed = speed  # wird im Coordinator durch 10 geteilt
    status.time = time
    status.belt_state = belt_state
    status.manual_mode = manual_mode
    status.rtime = rtime
    return status


class FakeController:
    """Ersetzt den BLE-Controller (kein echtes Bluetooth in Tests).

    last_status ist ein Klassenattribut: ein "neuer" Controller nach einem
    simulierten HA-Neustart meldet damit den zuletzt gesetzten Gerätestatus -
    genau wie das echte Gerät seinen Stand über einen BLE-Reconnect behält.

    ask_stats() liefert die Antwort wie das echte Gerät per
    Notification-Callback (on_cur_status_received) aus.
    """

    last_status = make_status()
    respond_to_stats = True  # False simuliert ein Gerät, das nicht antwortet
    fail_on_run = False  # True simuliert einen Verbindungsfehler

    def __init__(self) -> None:
        self.on_cur_status_received = None
        self.calls: list[tuple] = []

    async def run(self, address) -> None:
        self.calls.append(("run", address))
        if self.fail_on_run:
            raise BleakError("Verbindungsfehler (simuliert)")

    async def switch_mode(self, mode) -> None:
        self.calls.append(("switch_mode", mode))

    async def ask_stats(self) -> None:
        self.calls.append(("ask_stats",))
        # Wie das echte Gerät: Status-Antwort per Callback liefern
        if self.respond_to_stats and self.on_cur_status_received:
            self.on_cur_status_received(None, self.last_status)

    async def start_belt(self) -> None:
        self.calls.append(("start_belt",))

    async def stop_belt(self) -> None:
        self.calls.append(("stop_belt",))

    async def change_speed(self, speed) -> None:
        self.calls.append(("change_speed", speed))

    async def disconnect(self) -> None:
        self.calls.append(("disconnect",))


@pytest.fixture(autouse=True)
def enable_custom_integrations(enable_custom_integrations):
    """Lädt custom_components (HACS-Integration)."""
    yield


@pytest.fixture(autouse=True)
def mock_ble_controller():
    """Patcht den BLE-Controller, damit keine echte Bluetooth-Verbindung nötig ist."""
    FakeController.last_status = make_status()
    FakeController.respond_to_stats = True
    FakeController.fail_on_run = False
    with patch(
        "custom_components.walkingpad.coordinator.Controller", FakeController
    ):
        yield
    FakeController.last_status = make_status()
    FakeController.respond_to_stats = True
    FakeController.fail_on_run = False


@pytest.fixture(autouse=True)
def fast_sleep():
    """Beschleunigt asyncio.sleep."""

    async def _sleep(_delay):
        return None

    with patch("asyncio.sleep", _sleep):
        yield


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Erstellt einen Mock-Config-Entry für das WalkingPad."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=TEST_NAME,
        data={CONF_ADDRESS: TEST_ADDRESS, CONF_NAME: TEST_NAME},
        unique_id=TEST_ADDRESS,
    )
