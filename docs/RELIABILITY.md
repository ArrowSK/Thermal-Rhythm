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
- Explicit heating-only/cooling-only restrictions remain the default. The opt-in `pet_guard_cross_season` permits a coordinated zone to request the protected boundary, not the opposite-season comfort temperature, on a validated room breach. It overrides ordinary comfort inputs and known legacy season preference, not the master pause, external permission, explicit hold, unknown window/legacy-gate inputs, suspended season, unavailable role or equipment/ownership gates.
- Physical boiler space-heating shutdown, domestic hot water, native frost protection, backup recovery and actual heat delivery remain installation acceptance items; simulated tests cannot establish them.

### Opt-in clean restart

`resume_after_restart` is off by default. A supported standalone zone without backup or auxiliary equipment can save one checkpoint at HA shutdown, only while still explicitly armed, with no pending command, stable matching reported equipment mode/target and an available dependency index. The checkpoint expires after 30 minutes and is consumed before any automatic arming is attempted. A fresh report after the checkpoint, matching configuration and reviewed dependencies, a valid room reading where required, and all existing arm guards are necessary. Configuration reload, unclean shutdown, master pause, changed equipment, assumed/restored state, and unknown or stale evidence do not grant permission. Manual holds use existing reconciliation. This is not a guarantee of physical device state; native protections and installation acceptance remain necessary. The stationary fixed heater has its own existing recovery protocol.

### Stationary backup recovery

Do not drop backup heat merely because a boiler becomes available or reports heating while the room remains cold. The fixed-heater adapter now requires a safe room threshold, sustained qualifying recovery evidence and a newer measurement from the same source, and rechecks the same conditions after recording shutdown intent. The room can be warmed by the backup itself; neither the report nor the temperature establishes that the boiler is delivering heat. Existing hardware limits, combined-load authorization, ownership and no-retry behavior remain.

Fixed backup restore permission is bound to the effective configuration. Existing authorization records without the fingerprint require explicit rearming once, while unresolved command records are retained. Explicit global pause, external permission, external suspend switch (including unknown state) and runtime safety disarming revoke automatic restore permission. Frost and Pet Guard do not bypass explicit suspension. Equipment Health separately exposes reported mode/action, assumed state, independent activity feedback and insufficient thermal recovery; none is silently promoted to proof of heat delivery.

## Real-world behaviour — Checkpoint 2

The existing `pet_guard_cross_season` checkbox is explicitly labelled **Ignore seasonal restrictions for Pet Guard**. Off respects manual and automatic seasons for coordinated protection (temperature alarms remain active). On allows an explicit protective-boundary request outside the comfort season, not ordinary opposite-season comfort. The seasonal decision also applies to ordinary failover before backup selection. Dedicated, separately authorized emergency heating and always-on frost protection retain their independent policies. This intentionally changes the old automatic-season implicit protection exception: existing installations wishing to retain opposite-season Pet Guard operation must enable the checkbox. No protection setting overrides the hardware and dispatch safety gates.
