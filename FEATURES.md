# Features – Ideen für neue Funktionen

> Feature-Ideen für die WalkingPad-HA-Integration (`custom_components/walkingpad/`).
> Sammelsurium – noch nichts davon ist implementiert oder priorisiert.

---

## 🏃 Training & Statistik

### Wochen-/Monats-Statistik-Sensoren
Analog zu „Heute" (Reset Montag / 1. des Monats). Die Infrastruktur (Offset-Berechnung im
Coordinator) steht bereits – nur neue Sensoren + Reset-Logik nötig.

### Letzte Session / Historien-Sensor
Die `ph4-walkingpad`-Library kann `ask_hist()` – das Pad speichert letzte Sessions.
Als eigene Sensoren oder als Attribute am Status-Sensor („Letzte Session: Schritte, Distanz, Zeit").

### Trainingsziel ans Gerät senden
`set_pref_target()` existiert in der Library (Distanz-/Kalorien-/Zeit-Ziel).
Als Number-Entity + Status-Attribut „Ziel erreicht".

### Session-Werte über HA-Neustarts hinweg retten
Aktuell gehen Session-Werte verloren, wenn HA neu startet, während das Pad läuft.
Mit dem vorhandenen Store-Mechanismus lösbar (Session-Stand persistent machen).

---

## 🎛️ Steuerung & Komfort

### Geschwindigkeits-Rampe (Service)
Service `walkingpad.ramp`: fährt die Geschwindigkeit über N Sekunden schrittweise
hoch/runter. Schont den Motor und läuft angenehmer an als ein harter Sprung.

### Konfigurierbare Speed-Presets
Die 6 Speed-Buttons sind aktuell hardcodiert (`button.py`). Über den derzeit **leeren
OptionsFlow** pro Nutzer einstellbar machen (Werte, Namen, Icons, Anzahl).

### Auto-Start/Stop als Blueprint
Fertige Automation-Blueprints mitliefern, z. B. „Band stoppt, wenn ich das Pad verlasse"
(nutzt den vorhandenen Status-Sensor) oder „Starte mit 2 km/h wenn ich auf das Pad steige".

### Kindersicherung (Child-Lock) als Switch
`set_pref_child_lock()` existiert in der Library – als Switch-Entity exponieren.

### Display-Einstellungen
`set_pref_display()` / `set_pref_units_miles()` – Einheiten umschalten (km/mi) und
Display-Belegung als Switch/Select-Entities.

### Max-Speed & Start-Speed konfigurieren
`set_pref_max_speed()` / `set_pref_start_speed()` existieren in der Library –
als Number-Entities, damit das Pad auch ohne offizielle App komplett konfigurierbar ist.

---

## 🔧 Plattform & Betrieb

### Diagnose-Sensoren
Verbindungsqualität (RSSI), Anzahl Reconnects, letzte Fehlermeldung, Uptime der
BLE-Verbindung. Hilft massiv beim Debuggen der BLE-Strecke – gerade weil BLE
bekanntlich zickig ist.

### Batterie-Sensor (falls das Protokoll hergibt)
Prüfen, ob das C1 Batteriestands-Pakete sendet; falls ja, als Sensor exponieren.

### Sauberes Multi-Device
Services mit Targeting (siehe OPTIMIZATION.md Nr. 14) – dann wird die Integration
auch für Nutzer mit zwei Pads brauchbar.

### HACS-Default-Repository
Aktuell Installation als Custom Repository. Bei genug Feedback/Reifegrad ließe sich
ein PR an die HACS-Default-Liste stellen – mehr Sichtbarkeit, einfachere Installation.

---

## Nicht-Ziele (bewusst draußen lassen)

Gemäß den Projekt-Konventionen (AGENTS.md):

- ❌ **Keine Cloud-/Online-Features** – bleibt 100 % lokal.
- ❌ **Keine geschätzten/berechneten Werte** (z. B. Kalorien-Schätzung) – nur echte
  Gerätewerte.
