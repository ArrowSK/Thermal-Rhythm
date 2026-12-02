# Thermal Rhythm

Adaptive climate management for Home Assistant.

**Development preview — v0.8.0. Not released or ready for production installation.** The first approved installation is planned for v1.0.

Thermal Rhythm helps your home follow a comfortable daily temperature routine. It works through your existing Home Assistant thermostats and compatible climate devices, rather than replacing their manufacturer integrations. You can start with one radiator or boiler, and add cooling, presence, pet protection and other features as needed.

## What it does

- Adjusts recommended temperatures for the time of day, household presence and selected schedules.
- Supports gradual morning and evening temperature transitions, including external wake-up and bedtime helpers.
- Lets verified manual thermostat adjustments expire automatically, without permanently changing the schedule.
- Provides optional protected temperatures for pets, independent temperature monitoring and equipment-failure alerts.
- Coordinates supported heating and cooling equipment, with verified independent activity feedback and changeover protection.
- Offers optional backup climate equipment, circulation fans, and advanced radiator control under additional safety conditions.

The household-facing **Climate Control** dashboard is separate from the administrator's configuration panel. Routine operation does not send push notifications. Selected Companion App and Telegram destinations can receive confirmed incidents.

## Start here

| I want to… | Read |
|---|---|
| Understand the dashboard and change the temperature | [Everyday user guide](docs/USER_GUIDE.md) |
| Prepare a first installation | [Getting started](docs/GETTING_STARTED.md) |
| Understand a setting | [Settings guide](docs/SETTINGS_GUIDE.md) |
| Investigate a problem | [Troubleshooting](docs/TROUBLESHOOTING.md) |
| Move from Advanced Heating Control | [Migration guide](docs/MIGRATION_GUIDE.md) |
| Understand security and data handling | [Security and privacy](docs/SECURITY_PRIVACY.md) |
| Check whether this version is ready | [Release acceptance](docs/RELEASE_ACCEPTANCE.md) |

## Three ways to operate

**Observe** is the default. Thermal Rhythm calculates recommendations and monitors equipment without sending equipment commands. Existing controllers can remain active.

**Standalone** manages supported climate devices once explicitly armed. Other controllers for the same equipment must not compete with it.

**Compatibility** is an experimental heating-only mode. Thermal Rhythm supplies a target to a verified existing controller through a dedicated helper or supported virtual climate entity. That controller retains physical equipment control.

## Important limits

Automatic control is not a safety system. Pausing it does not turn off appliances. Pet Guard limits automatic targets and monitors temperature; it cannot guarantee a safe indoor temperature. Backup equipment requires verified hardware, independent safety and an explicit authorization policy. Shared physical equipment cannot be controlled independently by several zones.

No end-to-end manufacturer compatibility guarantee is made. Full AHC behavioural parity, shared-source room aggregation, physical testing, actual household usability and release acceptance remain open. See the [roadmap](docs/ROADMAP.md).

## Distribution

Home Assistant 2026.11+ is the initial target. The repository uses HACS integration metadata and is intended to use native update handling after publication. There is no separate updater. Do not install pre-1.0 builds in production or assume catalogue admission from passing validation.

## Development

Read [AGENTS.md](AGENTS.md) before making changes. Preserve working components, existing IDs and behaviour. See [architecture](docs/ARCHITECTURE.md), [technical reference index](docs/TECHNICAL_INDEX.md), [reliability](docs/RELIABILITY.md) and [validation](.github/workflows/validate.yml).

MIT licence. Independent community project; not affiliated with Home Assistant or any equipment manufacturer.
