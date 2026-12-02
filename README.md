# Thermal Rhythm

Adaptive climate management for Home Assistant.

**Development preview v0.7.0 — not ready for installation or production use.** No installation is planned before v1.0.

Thermal Rhythm aims to extend the functionality of Advanced Heating Control with adaptive daily temperature curves, household presence, protected Eco and Pet Guard, and coordinated heating and cooling. It is designed to work with existing climate entities, including boilers, radiator valves, heat pumps and air conditioners, without replacing manufacturer integrations.

## Current implementation

- Native configuration and options; Observe is the default.
- Comfort and Eco, local daily time periods (including overnight), optional existing HA schedule, household presence, open-window Eco, force Comfort/Eco, seasonal enable and manual hold inputs.
- Read-only recommendations, reasons and device-reported temperatures.
- Experimental Standalone heating setpoint control through an explicit non-restoring arm switch. Only an existing climate entity already in heat mode with single-setpoint support is eligible.
- Heating-only setpoint control never changes HVAC mode. Coordinated modes may change modes subject to verified interlocks. Seasonal disable and hold suspend writes; heating-only windows use Eco, not Off.
- Disarm on external target changes, unknown required inputs, command failures, missing acknowledgement, reload and restart. One pending request; minimum 60 seconds between commands; no blind retries.
- Optional smooth daily heating curves with fixed or dynamic wake-up and bedtime helpers.
- Optional Pet Guard / Protected Eco: bounded setpoints, inward device-step rounding, independent temperature monitoring, low/high/fault binary sensors and optional native HA persistent notifications.
- Optional outdoor-aware suspected ventilation detection, weather-season diagnostics and a paired cooling-device heating-write interlock.
- Optional cooling-only, combined and reversible shared-scope control with independent cooling curves, outdoor-aware seasonal demand, deadband, confirmed-off changeover and configurable compressor protection.
- Optional cooling device profiles using native fan/swing/preset actions or a verified discrete existing script. Heating-only control is unchanged.
- Equipment health, independent fault and power monitoring, native diagnostic alerts, and optional guarded secondary heating/cooling. Backup policy defaults to notify-only; active transfer requires independent hardware interlock evidence and suitable unattended equipment.
- Advanced policy inputs, bounded native/generic calibration, optional native valve requests and weekly manufacturer-native maintenance, dependency discovery, and a version-pinned AHC import preview / local rollback. Full behavioral parity and physical validation remain open.
- One shared reference temperature per scope; multi-room demand aggregation and end-to-end third-party adapter validation remain future work. No direct boiler/relay control.

Before any future test installation, disable other controllers for the same climate entity. External dependency discovery is read-only and incomplete; ownership outside Thermal Rhythm cannot be guaranteed. Never install on production before v1.0.

- Guided Observe-only setup, eight focused settings sections, a local admin sidebar with zone overview and visual base-curve editor, plus an optional read-only Lovelace card.
- Optional independently armed circulation-only fans with comfort, HVAC-follow and temperature-balancing policies, occupancy, quiet hours, max runtime and manual on/off override.

## Operating modes

- **Standalone:** manage supported existing climate entities.
- **Compatibility:** experimental dedicated heating target helper or verified native virtual climate; downstream controller remains sole physical equipment writer.
- **Observe:** evaluate decisions without sending equipment commands.

## Distribution and updates

The repository follows the Home Assistant Marketplace/HACS integration layout. Home Assistant 2026.11+ is the initial target. Marketplace will handle native update entities and version installation via Settings > Updates after publication. Releases will have matching manifest versions and GitHub release tags. No separate updater will be implemented.

Do not install pre-1.0 builds in a production system. Catalog submission and first production installation are deferred until the v1.0 acceptance gates pass.

## Development

Before modifying this repository, read [AGENTS.md](AGENTS.md), the repository-wide engineering, regression and safety contract. Preserve working components and make the smallest justified change.

Run the pure decision-engine tests with Python:
```sh
python -m unittest discover -s tests -v
```

See [roadmap](docs/ROADMAP.md), [architecture](docs/ARCHITECTURE.md) and [heating control](docs/HEATING.md) and [adaptive rhythm and protection](docs/RHYTHM.md), and [environment and HVAC coordination](docs/ENVIRONMENT.md) and [cooling and shared scope](docs/COORDINATION.md) and [resilience](docs/RESILIENCE.md).

See [AHC inventory](docs/AHC_PARITY.md) and [Compatibility and migration](docs/COMPATIBILITY.md) and [TRV control](docs/TRV_CONTROL.md).

## Safety

Software cannot guarantee actual indoor temperature or replace equipment protections. All future control modes must preserve native safety limits and offer a reversible migration.

MIT license. Independent community project; not affiliated with Home Assistant or any equipment manufacturer.

See [UI and circulation](docs/UI_CIRCULATION.md) for v0.6 configuration and limitations.

Optional verified manual thermostat overrides, timed release and automatic seasonal gate selection: [manual override and seasons](docs/MANUAL_OVERRIDE.md).

See [household dashboard and intelligent notifications](docs/DASHBOARD_NOTIFICATIONS.md) for v0.6.2. No remote notifications by default; master permission does not switch appliance power.

See [reliability and acceptance](docs/RELIABILITY.md) for v0.7 runtime gates and household usability checks.
