"""Konstanten für die WalkingPad Integration."""

from typing import Final

DOMAIN: Final = "walkingpad"

# Config
CONF_ADDRESS: Final = "address"
CONF_NAME: Final = "name"
CONF_SCAN_TIMEOUT: Final = "scan_timeout"

# Default Werte
DEFAULT_NAME: Final = "WalkingPad"
DEFAULT_SCAN_TIMEOUT: Final = 10

# Optionen
CONF_MODE_ON_CONNECT: Final = "mode_on_connect"

# Geschwindigkeiten
MIN_SPEED: Final = 0.5
MAX_SPEED: Final = 6.0
SPEED_STEP: Final = 0.5

# Update Interval
UPDATE_INTERVAL: Final = 1  # Sekunden

# Timeout beim Warten auf eine Status-Antwort des Geräts (Sekunden)
STATUS_TIMEOUT: Final = 3

# Reconnect-Backoff in Sekunden (nach dem letzten Wert bleibt es dabei)
RECONNECT_BACKOFF: Final = (5, 15, 30, 60, 120, 300)

# Service Namen
SERVICE_START: Final = "start"
SERVICE_STOP: Final = "stop"
SERVICE_SET_SPEED: Final = "set_speed"

# Attribute
ATTR_SPEED: Final = "speed"
ATTR_STEPS: Final = "steps"
ATTR_DISTANCE: Final = "distance"
ATTR_TIME: Final = "time"
ATTR_CALORIES: Final = "calories"
ATTR_BELT_STATE: Final = "belt_state"
ATTR_MODE: Final = "mode"
