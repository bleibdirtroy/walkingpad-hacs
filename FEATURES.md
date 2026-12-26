# Features – Ideen für neue Funktionen

> Feature-Ideen für die WalkingPad-HA-Integration (`custom_components/walkingpad/`).
> Stand 2026-12-26: bereinigt – nur noch belastbare Kandidaten, unsichere und
> erledigte Punkte sind unten kompakt dokumentiert.

---

## Kandidaten (nächste sinnvolle Schritte)

### 1. Geschwindigkeits-Rampe (Service)
Service `walkingpad.ramp`: fährt die Geschwindigkeit über N Sekunden schrittweise
hoch/runter. Schont den Motor und läuft angenehmer an als ein harter Sprung.
Reines Software-Feature, keine Geräteabhängigkeit. **Top-Kandidat.**

### 2. Konfigurierbare Speed-Presets
Die 6 Speed-Buttons sind aktuell hardcodiert (`button.py`). Über den vorhandenen
OptionsFlow (seit `mode_on_connect`) pro Nutzer einstellbar machen: Werte, Namen,
Icons, Anzahl.

### 3. Diagnose-Sensoren
Reconnect-Zähler, letzter Verbindungsfehler, Dauer der aktuellen Verbindung.
Durch die Backoff-/Reconnect-Logik (#6/#7) jetzt besonders hilfreich beim
Debuggen der BLE-Strecke. Bewusst **ohne RSSI** (stack-abhängig, unzuverlässig).

### 4. Auto-Start/Stop als Blueprint
Fertige Automation-Blueprints mitliefern, z. B. „Band stoppt, wenn ich das Pad
verlasse" (nutzt den Status-Sensor). Beachte: Reaktionen auf externe Starts
kommen mit bis zu 5 s Verzögerung (Leerlauf-Poll), danach 1 s.

### 5. Max-Speed & Start-Speed konfigurieren
`set_pref_max_speed()` / `set_pref_start_speed()` existieren in der Library –
sinnvoll z. B. als Sicherheitsbegrenzung. **Caveat:** Unser Speed-Clamp ist hart
auf 0,5–6,0 km/h verdrahtet und müsste mitziehen, sonst widersprechen sich
Pad und Integration.

---

## Tipp statt Feature: Wochen-/Monatsstatistik

Eigene Wochen-/Monats-Sensoren sind **nicht nötig**: Die HA-Integration
`utility_meter` erzeugt täglich/wöchentlich/monatlich Zähler aus einem
`TOTAL_INCREASING`-Sensor – und `sensor.walkingpad_total_steps` erfüllt das
bereits. Kostet nur YAML, null Integrations-Code. Vor eigenen Sensoren
ausprobieren.

---

## Langfristziel

**HACS-Default-Repository** – mehr Sichtbarkeit, einfachere Installation.
Aber erst nach etwas Realwelt-Betrieb mit der stabilisierten Version.

---

## Bewusst gestrichen / bereits erledigt (2026-12-26)

- **Multi-Device/Service-Targeting** – bereits mit Optimierung #14 umgesetzt.
- **Session-Werte über HA-Neustarts retten** – erledigt sich seit der Entscheidung
  „Band läuft bei HA-Neustart weiter": Das Pad behält seine Session-Zähler selbst,
  der Reconnect liest sie aus. Nur ein Power-Cycle am Pad während HA aus ist
  weiterhin ein Verlust (protokollbedingt).
- **Batterie-Sensor** – das C1 hat keinen Akku (Netzbetrieb).
- **Eigene Wochen-/Monats-Sensoren** – `utility_meter` erledigt das (siehe Tipp oben).
- **Letzte Session (`ask_hist`), Trainingsziel (`set_pref_target`), Child-Lock** –
  Library-Funktionen vorhanden, aber C1-Unterstützung unbestätigt; ohne positives
  Gerätetest-Ergebnis kein Code dafür.
- **Einheiten umschalten (km/mi)** – würde die fest metrische Umrechnung
  (`dist/100`, `speed/10`) brechen; nur mit mitlesender Einheiten-Logik sinnvoll.
- **Display-Einstellungen** – kosmetisch, zu niedriger Nutzwert.
- **RSSI-Diagnose** – stack-abhängig und unzuverlässig (Rest der Diagnose-Sensoren
  bleibt als Kandidat #3 bestehen).

---

## Nicht-Ziele (bewusst draußen lassen)

Gemäß den Projekt-Konventionen (AGENTS.md):

- ❌ **Keine Cloud-/Online-Features** – bleibt 100 % lokal.
- ❌ **Keine geschätzten/berechneten Werte** (z. B. Kalorien-Schätzung) – nur echte
  Gerätewerte.
