# Thermal Rhythm

Adaptive climate management for Home Assistant.

**Development preview v0.5.0 — not ready for installation or production use.** No installation is planned before v1.0.

Thermal Rhythm aims to extend the functionality of Advanced Heating Control with adaptive daily temperature curves, household presence, protected Eco and Pet Guard, and coordinated heating and cooling. It is designed to work with existing climate entities, including boilers, radiator valves, heat pumps and air conditioners, without replacing manufacturer integrations.

## Current implementation

- Native configuration and options; Observe is the default.
- Comfort and Eco, local daily time periods (including overnight), optional existing HA schedule, household presence, open-window Eco, force Comfort/Eco, seasonal enable and manual hold inputs.
- Read-only recommendations, reasons and device-reported temperatures.
- Experimental Standalone heating setpoint control through an explicit non-restoring arm switch. Only an existing climate entity already in heat mode with single-setpoint support is eligible.
- No HVAC on/off or mode changes. Seasonal disable and hold suspend writes; they do not turn equipment off. Open windows use Eco, not Off.
- Disarm on external target changes, unknown required inputs, command failures, missing acknowledgement, reload and restart. One pending request; minimum 60 seconds between commands; no blind retries.
- Optional smooth daily heating curves with fixed or dynamic wake-up and bedtime helpers.
- Optional Pet Guard / Protected Eco: bounded setpoints, inward device-step rounding, independent temperature monitoring, low/high/fault binary sensors and optional native HA persistent notifications.
- Optional outdoor-aware suspected ventilation detection, weather-season diagnostics and a paired cooling-device heating-write interlock.
- Optional cooling-only, combined and reversible shared-scope control with independent cooling curves, outdoor-aware seasonal demand, deadband, confirmed-off changeover and configurable compressor protection.
- Optional cooling device profiles using native fan/swing/preset actions or a verified discrete existing script. Heating-only control is unchanged.
- Equipment health, independent fault and power monitoring, native diagnostic alerts, and optional guarded secondary heating/cooling. Backup policy defaults to notify-only; active transfer requires independent hardware interlock evidence and suitable unattended equipment.
- Advanced policy inputs and a version-pinned AHC import preview / local rollback. Full parity remains open.
- One shared reference temperature per scope; multi-room demand aggregation and external controller adapters remain future work. No direct boiler/relay control.

Before any future test installation, disable other controllers for the same climate entity. Ownership outside Thermal Rhythm cannot be guaranteed or discovered automatically in this version. Never install on production before v1.0.

## Operating modes

- **Standalone:** manage supported existing climate entities.
- **Compatibility:** experimental dedicated heating target helper bridge; downstream controller remains sole equipment writer.
- **Observe:** evaluate decisions without sending equipment commands.

## Distribution and updates

The repository follows the Home Assistant Marketplace/HACS integration layout. Home Assistant 2026.11+ is the initial target. Marketplace will handle native update entities and version installation via Settings > Updates after publication. Releases will have matching manifest versions and GitHub release tags. No separate updater will be implemented.

Do not install pre-1.0 builds in a production system. Catalog submission and first production installation are deferred until the v1.0 acceptance gates pass.

## Development

Run the pure decision-engine tests with Python:
```sh
python -m unittest discover -s tests -v
```

See [roadmap](docs/ROADMAP.md), [architecture](docs/ARCHITECTURE.md) and [heating control](docs/HEATING.md) and [adaptive rhythm and protection](docs/RHYTHM.md), and [environment and HVAC coordination](docs/ENVIRONMENT.md) and [cooling and shared scope](docs/COORDINATION.md) and [resilience](docs/RESILIENCE.md).

See [AHC inventory](docs/AHC_PARITY.md) and [Compatibility and migration](docs/COMPATIBILITY.md).

## Safety

Software cannot guarantee actual indoor temperature or replace equipment protections. All future control modes must preserve native safety limits and offer a reversible migration.

MIT license. Independent community project; not affiliated with Home Assistant or any equipment manufacturer.
