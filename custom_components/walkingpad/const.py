"""Konstanten für die WalkingPad Integration."""

from typing import Final

DOMAIN: Final = "walkingpad"

# Default Werte
DEFAULT_NAME: Final = "WalkingPad"
DEFAULT_SCAN_TIMEOUT: Final = 10

# Optionen
CONF_MODE_ON_CONNECT: Final = "mode_on_connect"

# Geschwindigkeiten
MIN_SPEED: Final = 0.5
MAX_SPEED: Final = 6.0
SPEED_STEP: Final = 0.5

# Mindestabstand zwischen zwei BLE-Schreibzugriffen (Sekunden).
# Die Abstandslogik der ph4-Library ist fehlerhaft – wir erzwingen den
# Abstand selbst, damit das Pad keine Befehle verschluckt.
COMMAND_SPACING: Final = 0.7

# Update-Intervalle der automatischen Hintergrund-Abfrage (Sekunden).
# Aktivitaetsabhaengig: schnell waehrend das Band laeuft, langsam im Leerlauf.
# Befehle (Buttons/Services) gehen davon unabhaengig sofort durch und
# loesen einen sofortigen Refresh aus.
UPDATE_INTERVAL_RUNNING: Final = 1
UPDATE_INTERVAL_IDLE: Final = 5

# Timeout beim Warten auf eine Status-Antwort des Geräts (Sekunden)
STATUS_TIMEOUT: Final = 3

# Persistenz: spätestens alle X Sekunden speichern, wenn sich Werte geändert haben
SAVE_INTERVAL: Final = 300

# Reconnect-Backoff in Sekunden (nach dem letzten Wert bleibt es dabei)
RECONNECT_BACKOFF: Final = (5, 15, 30, 60, 120, 300)

# Service Namen
SERVICE_START: Final = "start"
SERVICE_STOP: Final = "stop"
SERVICE_SET_SPEED: Final = "set_speed"

# Attribute
ATTR_SPEED: Final = "speed"
