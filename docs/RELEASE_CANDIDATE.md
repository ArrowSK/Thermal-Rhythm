# Release candidate checklist — v0.9

This document records the original v0.9 candidate procedure. For the stable HACS release, follow [Getting started](GETTING_STARTED.md). Installation alone does not establish acceptance of automatic equipment control. The objective is to prove that existing functionality works and that failure cannot silently grant new authority.

## What was preserved

The climate policy, equipment adapters, integration domain, entity identities, options defaults, frontend resource paths, storage schema, dashboard design and notification delivery routes are unchanged except for targeted correctness and stale-configuration guards. Existing CI tests remain enabled. New work must follow [AGENTS.md](../AGENTS.md).

## Isolated acceptance

Use HA 2026.11.0 with simulated devices and a separate configuration directory. Never use a real heating device to inject failures. Run the existing validation workflow; record the exact tested commit and outcomes. Use the same version of the integration and its documentation throughout the trial.

| Scenario | Expected result |
|---|---|
| First setup, import, reload or restart | No equipment writes without explicit authorization. Observe stays read-only. |
| Configuration changes during operation | Old runtime cannot initiate new automatic commands; replacement starts disarmed. |
| Master OFF during a service call | No further automatic dispatch. Already submitted command cannot be recalled. Monitoring continues. |
| Storage write fails | Master stays closed; explain persistence failure. No hidden rearm. |
| Unknown sensor or equipment state | No unsafe automatic start. Acknowledge and inspect, not repeated retries. |
| Heating/cooling conflict | Preserve changeover and independent proof checks; surface a critical incident even if temperature is also outside the protected range. |
| Manual adjustment | Verified settled setpoint creates a temporary hold; expired hold returns to current schedule. Uncertain change disarms. |
| Shared equipment in two scopes | Refuse competing ownership; optional shared-boiler room demand is aggregated inside one verified scope. |
| Notification service failure | Climate loop continues. No blind resend; record uncertainty. |
| AHC import and rollback | Original external automation untouched. Import and rollback remain Observe; stable recommendation entity ID and unrelated options retained. Stale review rejected. |
| Non-admin and read-only users | Native HA permissions enforced; admin configuration inaccessible. |
| Dashboard | User customization survives reload and another specification request. Check actual phone and browser separately. |

Automated fixture tests use simulated devices with actual HA infrastructure, not real equipment. Test actual ordinary-user navigation, visual rendering and accessibility separately. A measured CPU benchmark of pure functions is not whole-system performance.

## Monitoring installation and later activation

1. Confirm candidate CI and review unresolved scope and safety gates in [Release acceptance](RELEASE_ACCEPTANCE.md).
2. Make a full HA backup and export existing thermostat automations, helpers, relevant entity/device IDs, dashboards, native schedules and control dependencies. Verify a restore path.
3. Identify the existing single writer for each appliance. Do not change any manufacturer integration or AHC automation. Record native fallback and how to operate the wall thermostat.
4. Install only the explicitly approved candidate using the agreed native update path. Create or retain an **Observe** zone. Leave the existing controller in charge. Review recommendations, diagnostics and resource usage across a representative daily cycle.
5. Check native thermostat feedback and fault handling with safe manufacturer-approved procedures. Do not simulate electrical failures, bypass lockouts, force heat/cooling concurrently or test unverified backup equipment.
6. Trial the household dashboard on a phone and browser. A household member should be able to understand the status, adjust temperature where supported, resume schedule and distinguish pause from appliance OFF without instruction from a developer.
7. Only after a separate authorization decision, resolve competing writers, enable the verified mode and explicitly arm the zone. Observe and check the first command against the real appliance. Do not activate secondary equipment or auxiliary paths until separately validated.

## Rollback

If unexpected operation, ambiguous feedback, unsupported controls or unacceptable resource use occurs: pause Thermal Rhythm, check the actual appliance, confirm any owned circulation fan stopped, and use safe native equipment controls. Pause does not turn off HVAC or undo a submitted command.

Restore the previous controller only when there is no competing writer. Roll back imported options in Observe or restore the verified HA backup if required. Retain the original controller, manufacturer integration and entity IDs. Confirm the original target, mode and physical response. Do not delete the working configuration as a troubleshooting shortcut.

Do not publish or submit to the catalogue while safety-relevant gaps remain. Report physical-device and household acceptance separately from automated CI. Shared-source aggregation is implemented for a restricted verified topology. Full AHC semantic parity and remaining scope differences need explicit decisions rather than silent removal.
