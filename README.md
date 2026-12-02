# Thermal Rhythm

Adaptive climate management for Home Assistant.

**Development preview v0.1.0 — not ready for installation or production use.** No installation is planned before v1.0.

Thermal Rhythm aims to extend the functionality of Advanced Heating Control with adaptive daily temperature curves, household presence, protected Eco and Pet Guard, and coordinated heating and cooling. It is designed to work with existing climate entities, including boilers, radiator valves, heat pumps and air conditioners, without replacing manufacturer integrations.

## Current implementation

- Observe-only configuration through the Home Assistant UI.
- One existing climate entity per observation entry; configure multiple entries independently.
- A configurable reference temperature, bounded by reported equipment limits and increments.
- A read-only recommended temperature sensor with decision reason and reported equipment state.
- Event-driven updates, options reload and unload support.
- Original climate entities are never modified. No service calls, network polling or custom updater.

The current reference is static, not an adaptive curve. Dual setpoint devices are observed but not actively managed. No heating, cooling, Pet Guard, AHC replacement, or compatibility control is implemented yet.

## Planned modes

- **Standalone:** manage supported existing climate entities.
- **Compatibility:** pass targets through supported controller interfaces.
- **Observe:** evaluate decisions without sending equipment commands.

## Distribution and updates

The repository follows the Home Assistant Marketplace/HACS integration layout. Home Assistant 2026.11+ is the initial target. Marketplace will handle native update entities and version installation via Settings > Updates after publication. Releases will have matching manifest versions and GitHub release tags. No separate updater will be implemented.

Do not install pre-1.0 builds in a production system. Catalog submission and first production installation are deferred until the v1.0 acceptance gates pass.

## Development

Run the pure decision-engine tests with Python:
```sh
python -m unittest discover -s tests -v
```

See [roadmap](docs/ROADMAP.md) and [architecture](docs/ARCHITECTURE.md).

## Safety

Software cannot guarantee actual indoor temperature or replace equipment protections. All future control modes must preserve native safety limits and offer a reversible migration.

MIT license. Independent community project; not affiliated with Home Assistant or any equipment manufacturer.
