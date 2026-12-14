# Ventilation Control (Lüftersteuerung)

Home Assistant integration that controls fans by room humidity, dehumidifying with outdoor air
(absolute humidity), and air quality (CO₂ / VOC) – with quiet times, run-time limits and power
monitoring. No helpers needed: every setting is an entity of the fan's device.

## Fan types

| Type | What is controlled |
|---|---|
| Simple fan | on/off |
| Fan with its own automatic | its power supply (e.g. a Shelly relay); it only gets power while needed |
| Fan with stages | `fan.*` percentage, stage 1…n – automatic by demand or always a fixed stage |

## Rules (combine as you like)

- **Room humidity** – on from / normal humidity (off below) with run-on time.
- **Dehumidify with outdoor air** – absolute humidity inside vs. outside, hysteresis,
  frost protection, door switch-off.
- **Air quality** – on/off thresholds; with stages the stage rises with worse air.

## Protection and times

- Minimum run time, maximum run time with pause afterwards.
- **Quiet time** (e.g. 21:00–07:00): fan stays off (or at stage 1 at most). Optional **exception**:
  with very high humidity or very bad air it may run for a limited time.
- **Power monitoring**: detects whether a fan with its own automatic is running. Optionally its
  power is switched off as soon as it has stopped by itself.
- After a power outage of the relay the state is checked immediately; a relay that came back
  "on" although nothing is needed is switched off.
- Switch **Automatic** pauses the control.

## Installation

HACS → custom repository → this repo (category integration), then
*Settings → Devices & services → Add integration → Ventilation Control*, once per fan.
