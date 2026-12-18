<div align="center">
  <img src="custom_components/thermal_rhythm/brand/icon.png" alt="Thermal Rhythm logo — a warm temperature curve and cool protection boundary" width="128" height="128">

  <h1>Thermal Rhythm</h1>
  <p><strong>Your home has a rhythm. Its climate should follow it.</strong></p>
  <p>Adaptive heating and cooling for Home Assistant.</p>

  <p>
    <a href="https://github.com/ArrowSK/Thermal-Rhythm/actions/workflows/validate.yml"><img alt="Validation workflow status" src="https://github.com/ArrowSK/Thermal-Rhythm/actions/workflows/validate.yml/badge.svg?branch=main"></a>
    <a href="https://github.com/ArrowSK/Thermal-Rhythm/blob/main/CHANGELOG.md"><img alt="Development version" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FArrowSK%2FThermal-Rhythm%2Fmain%2Fcustom_components%2Fthermal_rhythm%2Fmanifest.json&amp;query=%24.version&amp;label=Development&amp;color=64748b&amp;style=flat-square"></a>
    <a href="https://github.com/ArrowSK/Thermal-Rhythm/blob/main/hacs.json"><img alt="Minimum Home Assistant version" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FArrowSK%2FThermal-Rhythm%2Fmain%2Fhacs.json&amp;query=%24.homeassistant&amp;label=Home%20Assistant%20%E2%89%A5&amp;color=18bcf2&amp;style=flat-square&amp;logo=homeassistant"></a>
    <a href="https://github.com/ArrowSK/Thermal-Rhythm/blob/main/hacs.json"><img alt="HACS integration layout" src="https://img.shields.io/badge/HACS-Integration-41bdf5?style=flat-square"></a>
    <a href="https://github.com/ArrowSK/Thermal-Rhythm/blob/main/LICENSE"><img alt="MIT licence" src="https://img.shields.io/github/license/ArrowSK/Thermal-Rhythm?style=flat-square&amp;color=64748b"></a>
  </p>

  <p>
    <a href="docs/USER_GUIDE.md">User guide</a> ·
    <a href="docs/GETTING_STARTED.md">Getting started</a> ·
    <a href="docs/SETTINGS_GUIDE.md">Settings</a> ·
    <a href="docs/ROADMAP.md">Roadmap</a> ·
    <a href="https://github.com/ArrowSK/Thermal-Rhythm/issues">Issues</a>
  </p>
</div>

> [!IMPORTANT]
> Start in Observe mode and verify the behaviour of your own equipment before enabling automatic control. The integration cannot guarantee appliance compatibility or a safe room temperature; see [important limits](#important-limits) and the [production validation protocol](docs/PRODUCTION_VALIDATION.md).

Thermal Rhythm helps your home follow a comfortable daily temperature routine. It works through your existing Home Assistant thermostats and compatible climate devices, rather than replacing their manufacturer integrations. You can start with one radiator or boiler, and add cooling, presence, pet protection and other features as needed.

## Features at a glance

- Adjusts recommended temperatures for the time of day, household presence and selected schedules.
- Supports gradual morning and evening temperature transitions, including external wake-up and bedtime helpers.
- Lets verified manual thermostat adjustments and guarded heating/cooling target requests expire automatically, without permanently changing the schedule.
- Provides optional protected temperatures for pets, independent temperature monitoring and equipment-failure alerts.
- Can use a second room-temperature sensor if the primary reading becomes stale or unavailable, with the selected source visible.
- Coordinates supported heating and cooling equipment, with verified independent activity feedback and changeover protection.
- Offers optional backup climate equipment, circulation fans, and advanced radiator control under additional safety conditions.

Choose [Classic or Console](docs/USER_GUIDE.md#choose-the-dashboard-style) from **Dashboard style** on Overview. The household-facing **Climate Control** dashboard is separate from the administrator's configuration panel. Routine operation does not send push notifications. Selected Companion App and Telegram destinations can receive confirmed incidents, with individual preferences and optional grouping of related noncritical alerts.

## Installation

Thermal Rhythm is available in the [default HACS catalog](https://github.com/hacs/default/blob/master/integration). No custom repository is required.

1. In HACS, find **Thermal Rhythm** under integrations and download it.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services**, select **Add integration**, and add **Thermal Rhythm**.
4. Begin in Observe mode and follow [Getting started](docs/GETTING_STARTED.md) to verify your devices and settings before enabling automatic control.

If the integration is already installed, use HACS to update it. Keep your existing zones and settings.

## Documentation

| I want to… | Read |
|---|---|
| Understand the dashboard and change the temperature | [Everyday user guide](docs/USER_GUIDE.md) |
| Check whether my boiler supports gentle heating | [Modulating boilers](docs/BOILER.md) |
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

No end-to-end manufacturer compatibility guarantee is made. Verified shared-boiler room-demand aggregation is available as an opt-in development feature; [topology and restrictions](docs/SHARED_HEATING.md). Full AHC behavioural parity, physical testing, actual household usability and release acceptance remain open. See the [roadmap](docs/ROADMAP.md).

## Distribution

Home Assistant 2026.11 or later is required. Install and update the integration through HACS. Restart Home Assistant after downloading an update and check the zone and equipment state.

## Development

Read [AGENTS.md](AGENTS.md) before making changes. Preserve working components, existing IDs and behaviour. See [architecture](docs/ARCHITECTURE.md), [technical reference index](docs/TECHNICAL_INDEX.md), [reliability](docs/RELIABILITY.md) and [validation](.github/workflows/validate.yml).

MIT licence. Independent community project; not affiliated with Home Assistant or any equipment manufacturer.
