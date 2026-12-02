# v0.7 reliability and household usability

Development milestone, not a released or installed integration. The official pytest-homeassistant version matches HA 2026.11.0; the runtime job uses the real HA entity registry, config-entry lifecycle, services, and Lovelace WebSocket API with simulated source states. Existing pure and simulated adapter suites remain separate.

## Household acceptance
- Open Climate Control: see plain-language status and current/target temperature without advanced settings.
- For a verified, armed standalone heating zone, use the native temperature dial with current temperature as primary display; manual changes use the configured temporary hold policy. When the gate or zone is paused or the source is not in heat, the overview hides that dial.
- Resume schedule through a native button where configured. Global OFF pauses automatic writes but not native equipment. ON permits explicit zone rearming; the zone switch is plainly labelled.
- Equipment modes and direct controls are separate. No HVAC-mode quick controls in the everyday view. Technical configuration remains in the admin panel.
- History and Health are separate; use ordinary HA native controls and accessibility.
- Generated dashboard is still a snapshot. An existing user dashboard will not be overwritten. Since v0.9, verified coordinated single-device-per-role zones use native guarded temporary-target controls. Other unsupported or unverified devices use Equipment. A household usability trial and browser/Companion rendering test are required before final acceptance. Native thermostat changes are not guaranteed safe if communication or protection fails.

## Reliability
- Unexpected evaluation errors disarm control and auxiliary sessions, clear backup authorizations, and expose an error status. Listener errors cannot block other listeners. Recheck global permission and overlapping equipment claims immediately before dispatch.
- Multiple independent zones supported. Separate active zones sharing a climate device, backup, auxiliary actuator or compatibility target are rejected; do not aggregate demand using duplicated ownership. Within a single configured scope existing heat/cool arbitration remains authoritative. Since v0.9, opt-in shared-boiler aggregation reads local thermostats under a verified single-owner heating topology; see [shared heating](SHARED_HEATING.md).
- Test real setup/reload/unload, stable unique IDs, global pause and explicit rearm, independent zones, and native dashboard create/save/read and rejection of read-only users from administrator configuration endpoints. Simulated tests cover shared claims, failure isolation and previously implemented manual/backup/incident paths.
- Do not infer physical operation from service success. Actual device and native controller testing, full migration rollback, broader security/permission and browser acceptance, persistent restart validation, measured Pi performance and Marketplace topics validation remain required.
