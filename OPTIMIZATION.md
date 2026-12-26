# Optimization – Stabilität & Performance

> Optimierungspotenziale für die WalkingPad-HA-Integration (`custom_components/walkingpad/`).
> **Nur Stabilität und Performance – keine neuen Funktionen.**
>
> **Stand: Alle Punkte umgesetzt.** Die Häkchen markieren die implementierten Fixes,
> die Anmerkungen beschreiben die Umsetzung. Getestet mit `pytest tests` (32 Tests).

---

## 🔴 Konkrete Bugs

### [x] 1. Statistik-Laden hing am `_async_setup`-Hook (versionsabhängig)
**Datei:** `coordinator.py`, `__init__.py`

**Korrektur zum ursprünglichen Befund:** `_async_setup()` wird in aktuellen HA-Versionen
doch aufgerufen – der `DataUpdateCoordinator` hat den Hook aber erst **seit HA 2024.8**
eingeführt. Da `hacs.json` **HA 2024.1.0** als Minimum deklariert, wurde die gespeicherte
Statistik auf HA 2024.1–2024.7 tatsächlich nie geladen (Gesamt-Werte resetten dort bei
jedem Neustart).

**Umsetzung:** `_async_setup()`-Override entfernt; `async_setup_entry()` ruft jetzt
explizit `await coordinator._async_load_stats()` auf – versionsunabhängig.

### [x] 2. Race Condition zwischen BLE-Thread und Event-Loop
**Datei:** `coordinator.py` (`_on_status`, `_handle_status`)

**Umsetzung:** `_on_status` (läuft im bleak-Thread) reicht den Status jetzt nur noch per
`hass.loop.call_soon_threadsafe()` an den Event-Loop weiter. `_handle_status` (mit
`@callback`) setzt `_last_status` und das `asyncio.Event` – sämtliche Zustandszugriffe
laufen damit im Event-Loop.

### [x] 3. Commands konnten sich auf dem BLE-Bus überlappen
**Datei:** `coordinator.py`

**Umsetzung:** Der zuvor ungenutzte `self._lock` schützt jetzt **alle** Controller-Zugriffe:
`ask_stats` im Polling, alle Commands (über die neue Helper-Methode `_async_command`),
Connect und Disconnect. `_async_connect` prüft nach dem Lock-Acquire doppelt, damit
parallele Tasks nicht doppelt verbinden.

### [x] 4. `async_step_bluetooth` kaputt (Dict-Zugriff auf Objekt)
**Datei:** `config_flow.py`

**Umsetzung:** `discovery_info["address"]` → `discovery_info.address` (bzw. `.name`).
Der `BluetoothServiceInfoBleak`-Import ist nur noch unter `TYPE_CHECKING`, damit der
Config Flow nicht die komplette Bluetooth-Komponente zur Importzeit lädt.

### [x] 5. „unavailable" als String-State statt `available`-Property
**Datei:** `sensor.py`, `entity.py`

**Umsetzung:** Neue Basis-Entity `WalkingPadEntity` (in `entity.py`) mit
`available`-Property (nur verfügbar bei erfolgreichem Update **und** vorhandenen Daten).
Alle Sensoren geben bei fehlenden Daten `None` statt `0.0` bzw. `"unavailable"` zurück.

---

## 🟠 Verbindungs- & Reconnect-Stabilität

### [x] 6. Kein Backoff beim Reconnect
**Datei:** `coordinator.py`, `const.py`

**Umsetzung:** `RECONNECT_BACKOFF = (5, 15, 30, 60, 120, 300)` Sekunden. Nach einem
Fehlversuch wartet `_async_update_data` die Backoff-Zeit ab, bevor neu verbunden wird
(danach bleibt es bei 300 s). Bei Erfolg wird der Zähler zurückgesetzt.

### [x] 7. Alter Controller wurde nicht aufgeräumt
**Datei:** `coordinator.py` (`_async_connect`)

**Umsetzung:** Vor jedem Neuverbindungsversuch wird der alte Controller per
`disconnect()` aufgeräumt (auch im Fehlerfall des neuen Verbindungsversuchs).

### [x] 8. `except Exception` zu breit in `_async_update_data`
**Datei:** `coordinator.py`

**Umsetzung:** `BleakError`/`TimeoutError` beim Status-Abruf markieren die Verbindung
als tot (`_connected = False` → Reconnect); alle anderen Fehler liefern `UpdateFailed`
ohne Reconnect. Beim Connect bleibt das breite `except` bewusst an der Boundary.

### [x] 9. `switch_mode(MODE_MANUAL)` bei jedem Connect überschrieb die Nutzer-Einstellung
**Datei:** `coordinator.py`, `config_flow.py`, `__init__.py`

**Umsetzung:** Neue Option `mode_on_connect` (Standard: an) im zuvor leeren OptionsFlow.
Bei „aus" behält das Pad nach dem Verbinden seinen Modus. Options-Änderungen laden den
Entry über einen Update-Listener neu.

### [x] 10. Setup schlug fehl, wenn das Pad beim HA-Start nicht erreichbar war
**Datei:** `__init__.py`

**Umsetzung:** `async_config_entry_first_refresh()` → `async_refresh()`: Der Entry lädt
immer, die Entities sind bei fehlender Verbindung `unavailable`, und der Coordinator
verbindet im Hintergrund mit Backoff nach, sobald das Pad in Reichweite ist.

---

## 🟡 Performance & Code-Qualität

### [x] 11. Polling war ineffizient (festes `sleep(1.0)`)
**Datei:** `coordinator.py`

**Umsetzung:** Statt fest 1 s zu schlafen, setzt der BLE-Callback ein `asyncio.Event`;
`_async_update_data` wartet mit `STATUS_TIMEOUT` (3 s) darauf. Ein Update-Zyklus dauert
jetzt so lange, wie das Gerät wirklich für die Antwort braucht. Die festen Sleeps nach
Commands (`0.3`/`0.5` s) sind ebenfalls entfallen – `async_request_refresh()` holt den
neuen Stand direkt ab.

### [x] 12. Seiteneffekte in Properties
**Datei:** `sensor.py`, `coordinator.py`

**Umsetzung:** Die komplette Tages-Logik (`_calculate_daily` inkl. Zustandsänderungen)
liegt jetzt im Coordinator (`_async_update_data`); die Daily-Sensoren sind reine
Coordinator-Sensoren ohne eigene Logik.

### [x] 13. Tages-Startwerte in State-Attributen statt im Store
**Datei:** `coordinator.py`, `sensor.py`

**Umsetzung:** `daily_date`, `daily_start_steps`, `daily_start_distance` werden im
vorhandenen Coordinator-Store persistiert. `RestoreEntity` und die State-Attribute sind
entfallen.

### [x] 14. Services feuerten auf ALLE Geräte und wurden nie deregistriert
**Datei:** `__init__.py`, `services.yaml`

**Umsetzung:** Services werden nur noch einmal registriert (Guard über
`has_service`) und beim Unload des letzten Entries entfernt. Über
`async_extract_config_entry_ids` unterstützen sie jetzt Targets (Entity/Device/Area);
ohne Target gilt weiter „alle WalkingPads" (Bestandsverhalten). `services.yaml` deklariert
entsprechende Target-Selektoren.

**Versionskompatibilität:** Die Signatur des Helpers ändierte sich in HA 2025.12
(`hass`-Argument entfiel, in 2026.10 entfernt). `_async_extract_entry_ids()` in
`__init__.py` versucht zuerst die neue Signatur und fällt per `TypeError` auf die alte
zurück – dadurch bleibt die in `hacs.json` deklarierte Mindestversion (2024.1.0)
einhaltbar. Wird der Shim irgendwann entfernt, muss die Mindestversion auf 2025.12
angehoben werden.

### [x] 15. Doppelter / inkonsistenter Code & tote Variablen
**Dateien:** `entity.py` (neu), `sensor.py`, `button.py`, `number.py`, `const.py`

**Umsetzung:** Gemeinsame Basis-Entity `WalkingPadEntity` mit einheitlicher
`DeviceInfo` (inkl. `sw_version`) für Sensoren, Number und Buttons. Entfernt:
`_attr_unique_id_suffix`, ungenutzte Konstanten (`CONF_SCAN_TIMEOUT`, `ATTR_CALORIES`,
`ATTR_STEPS`, `ATTR_DISTANCE`, `ATTR_TIME`, `ATTR_BELT_STATE`, `ATTR_MODE`,
doppelte `CONF_ADDRESS`/`CONF_NAME`), doppelte `_device_info()`-Definitionen.
Der OptionsFlow hat jetzt Inhalt (siehe Nr. 9).

### [x] 16. Reset-Erkennung heuristisch / Datenverlust bei Absturz
**Datei:** `coordinator.py`

**Umsetzung:** Der Store wird jetzt zusätzlich **debounced** gespeichert: ändert sich
der Geräte-Stand, wird spätestens alle `SAVE_INTERVAL` (300 s) geschrieben (bisher nur
bei Reset und sauberem Disconnect). Bei einem Absturz gehen so max. ~5 min Schritte
verloren statt der ganzen Session seit dem letzten Reset. Die heuristische Reset-Erkennung
allein (Wert kleiner als vorher) bleibt protokollbedingt – als Limitation dokumentiert.

---

## Empfohlene Reihenfolge (erledigt)

1. ~~Nr. 1~~ – Statistik-Laden explizit im Setup
2. ~~Nr. 2 + 3~~ – Thread-Safety & Lock
3. ~~Nr. 4~~ – Bluetooth-Discovery-Fix
4. ~~Nr. 6 + 7~~ – Reconnect-Backoff & Controller-Aufräumen
5. ~~Rest~~ – alle weiteren Punkte ebenfalls umgesetzt

## Offene Punkte / bewusst nicht geändert

- **Version?** `manifest.json` steht noch auf 1.1.1 – vor einem Release auf 1.2.0 bumpen
  (neue Option + Verhaltensänderungen) und Tag setzen (siehe AGENTS.md).

## Nachträgliche Entscheidungen

- **COMMAND_SPACING (0,7 s) zwischen BLE-Schreibzugriffen erzwungen (2026-12-26).**
  Hintergrund: Stop-/Speed-Befehle gingen gelegentlich verloren („muss öfter drücken").
  Die Abstandslogik der ph4-Library (`minimal_cmd_space = 0.69`) ist fehlerhaft – sie
  wartet die vergangene statt der Restzeit – sodass Befehle zu dicht auf Poll-`ask_stats`
  folgen und vom Pad verschluckt werden konnten. Der neue Helfer `_async_send` erzwingt
  den Abstand für alle Schreibzugriffe (Poll, Befehle, Modus-Wechsel beim Connect) unter
  dem bestehenden Lock. Bewusst **ohne** Erfolgskontrolle/Retry: Das Band beschleunigt
  und abbremst über Sekunden, eine naive „Speed == Soll"-Prüfung würde Fehl-Retryen
  auslösen. Falls Befehle trotzdem verloren gehen, wäre ein rampen-awarer Retry der
  nächste Schritt. Test: `test_async_send_enforces_command_spacing`.
- **`UPDATE_INTERVAL` aktivitätsabhängig: 1 s beim Laufen / 5 s im Leerlauf
  (2026-12-26, Nutzerentscheidung).** Der Coordinator setzt `update_interval` am Ende
  jedes Updates abhängig von `is_running` (belt_state == Läuft ODER Speed > 0); Start
  und Disconnect beginnen im Leerlauf-Intervall. Befehle (Buttons, Number, Services)
  sind davon unberührt: Sie werden sofort gesendet und lösen einen sofortigen Refresh
  aus (`async_request_refresh`, Immediate-Debouncer). Zuvor galt fest 5 s, davor 1 s.
  Ein wachsendes Intervall (2 → 5 → 10 …) und ein Push-Refresh bei spontanen
  Geräte-Paketen wurden verworfen (letzteres, weil die Referenzprojekte alle aktiv
  pollen und spontane Pakete nicht belegt sind). Bekannter Trade-off: Ein externer
  Start (Fernbedienung) im Leerlauf wird erst beim nächsten langsamen Poll bemerkt
  (bis zu 5 s), danach schaltet die Integration automatisch auf 1 s um.
- **`async_disconnect()` stoppt das Band nicht mehr.** Zuvor wurde beim Unload/HA-Neustart
  `stop_belt()` gesendet. Nach Nutzerentscheidung gilt: HA ausschalten heißt nicht Band
  anhalten – es wird nur die BLE-Verbindung getrennt. Die Schritte während der HA-Auszeit
  gehen nicht verloren: Beim Reconnect meldet das Pad seine aktuellen Session-Zähler,
  die Gesamt-Statistik zählt einfach weiter (Test: `test_unload_does_not_stop_belt`,
  `test_no_double_counting_after_restart`).

---

## Offene Beobachtung / Todo (seit 2026-12-26)

**Symptom (Nutzerbeobachtung):** Ist das Pad ~3 Tage nicht verfügbar, wirkt die Integration
in HA anschließend deaktiviert; erst ein manueller Neustart der Integration macht sie wieder
nutzbar. Nach Design müsste der Coordinator aber alle ≤5 min (Backoff-Kappe) weiter
verbinden und der Entry geladen bleiben – irgendwo hängt also etwas.

**Hypothesen:**
1. **Pad im Deep-Sleep** – advertised nicht mehr und wacht erst bei physischer Interaktion
   auf. Erklärt, warum „Neustart" scheinbar hilft: Man steht dabei zufällig am Pad.
2. **BlueZ-Gerätecache abgelaufen** – `connect()` per MAC ohne vorherigen Scan schlägt nach
   langer Abwesenheit dauerhaft fehl (bleak-Doku: erst scannen, dann verbinden).
   Kandidat-Fix: Scan-vor-Connect in `_async_connect()`.
3. **Entry-Zustand in HA unklar** – geladen mit unavailable-Entitäten vs. fehlgeschlagen.

**Diagnose-Checkliste beim nächsten Auftreten (Nutzer notiert):**
1. HA-Integrationsseite: Entry geladen (rote unavailable-Entitäten) oder fehlgeschlagen/deaktiviert?
2. Reagiert das Pad auf Tastendruck (Display wacht auf)? Ist es per `bluetoothctl`/CLI-Scan sichtbar?
3. HA-Logs zum Zeitpunkt notieren (Filter: `walkingpad`, `bleak`).
