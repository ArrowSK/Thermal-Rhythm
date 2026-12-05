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

## Safety hardening — Checkpoint 1

- Always-on room frost protection overrides ordinary season/presence policies, not an explicitly configured external permission, the master pause, Observe mode or the existing equipment/ownership gates. A revoked or unknown external permission also closes the common dispatch gate, including during asynchronous preparation of a command; it does not recall a command already sent or imply physical shutdown.
- Room measurements outside the existing shared-room plausibility range (-30 to 60 °C inclusive), non-finite readings, future timestamps and stale reports are unusable control evidence. A valid configured fallback may be selected; if neither sensor is usable, do not infer a temperature or issue new temperature commands. An implausible reading is not proof of a real temperature breach. A plausible but biased or repeated cached reading remains possible.
- Explicit heating-only/cooling-only restrictions, unknown safety inputs and the existing general restart/disarm contract remain unchanged. The documented stationary fixed-heater restart exception continues to require saved permission and revalidation. A general autonomous restart policy or permission to override an explicitly disabled equipment role requires a separate reviewed safety contract.
- Physical boiler space-heating shutdown, domestic hot water, native frost protection, backup recovery and actual heat delivery remain installation acceptance items; simulated tests cannot establish them.
