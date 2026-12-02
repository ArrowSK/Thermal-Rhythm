# Equipment resilience and air circulation — proposed pre-v1.0 requirements

Status: design specification, not implemented. No production installation before v1.0.

## Equipment roles and ownership

A shared thermal scope can have prioritized primary and backup heating and cooling equipment, optional auxiliary capacity, reversible HVAC and optional non-heating circulation fans. Backup equipment is not equivalent to additional parallel equipment. Keep a single arbitration and ownership path, including any external controller. Require explicit equipment role, scope, capability, independent activity evidence, allowed operating limits and user opt-in. Prefer standard climate and fan entities; use existing verified adapters only when needed. Never infer physical overlap, electrical capacity, or appliance safety from entity IDs.

## Health and failure detection

Distinguish communication availability, fresh independent activity evidence, appliance faults/lockouts, power supply state, observed target and actual indoor temperature. Unavailable does not mean off, available does not mean operational. Detect failed starts, unacknowledged commands, missing/contradictory activity evidence, persistent temperature deficit with demand, failed shutdown and sensor failures. Temperature trend alone is supporting evidence, not proof of failure. Allow configurable reporting age, startup grace, minimum observation time and recovery verification. Do not retry unknown or toggle-only commands, bypass a safety lockout, or reset a safety switch. Keep control authorization and appliance safety separate from demand.

## Safe failover and recovery

Proposed explicit states: normal, suspect, failed, waiting_for_confirmation, backup_ready, backup_active, recovery_verification, manual_intervention, unavailable. Alert when a fault occurs even if indoor temperature is adequate. Start a backup only when there is actual demand, valid temperature data, confirmed safe equipment state, known electrical capacity, applicable native protections and authorization. Default: notify only. Manual approval is a separate policy, not a way to bypass safety. Automatic operation requires a manufacturer-approved unattended installation (e.g. suitable fixed heater or approved heat pump); exclude ordinary portable space heaters from unattended automatic operation. No automatic power cycling, gas safety resets, or raw relay/power switching to simulate a thermostat.

Same-mode failover is not automatically safe: an unreachable primary may still operate or restart unexpectedly. Require independent verified isolation/inactive evidence and configured prevention of uncontrolled concurrent load before starting a replacement. If confirmation is absent, notify and wait. Opposite-mode activation always requires existing break-before-make, fresh shutdown proof and dwell across all relevant primary, backup and auxiliary equipment, including reversible units. Do not disable domestic hot water or native frost protection. Auxiliary simultaneous same-mode operation requires a separately approved capacity/electrical policy, not default failover.

Backup maintains a configured protected/essential target rather than normal comfort by default. Alert if the available equipment cannot serve the demand, including a Pet Guard boundary. Do not treat backup availability as guaranteed heat delivery. Use independent temperature trend to check recovery; optionally estimate time to boundary from sufficient recent observations and report uncertainty. Escalate faults, approaching boundaries, unsuccessful recovery and actual boundary violations using deduplicated native HA entities/notifications and optional user-configured notification actions. Do not publish private contact details or automatically contact people without configuration. Do not assume a sensor's location represents every room.

After power restoration, observe startup grace and manufacturer compressor restart intervals. Revalidate sensor freshness, ownership, activity, power capacity and mode; do not infer off from lack of communication. Persist fault history where appropriate; preserve the current explicit arming requirement after HA restart until a separately reviewed safe autonomous recovery policy exists. Recovery of a primary device is not proof of successful heating/cooling: verify function, safely stop backup and confirm shutdown before return. Manual holds, external changes and unsafe conflicts suspend writes; keep diagnostics and alerts running. No automatic bypass of disarm or safety interlocks. Observe mode never sends equipment commands. An independent native thermostat and suitable emergency plan are required for outages that take down HA or communications; software cannot operate without power.

## Optional Air Circulation module

Support existing HA fan entities and verified on/off/percentage actions, not proprietary IR drivers. Fans must be explicitly classified as circulation-only, never fan heaters, HVAC cooling or fresh-air ventilation. Off by default. Modes: disabled, occupied comfort, HVAC-follow, measured temperature balancing, optional timed/manual circulation. Default no operation in empty rooms for perceived cooling. Optional circulation while unoccupied only for a measured distribution purpose, within configured quiet hours, max runtime and speed, independent equipment limits and explicit opt-in. Allow one or more room fans; do not assume a tower fan can resolve vertical stratification. Temperature balancing uses two correctly placed, fresh sensors and a configurable difference with hysteresis; one sensor permits only comfort/HVAC-follow. Fan speed, oscillation, quiet/sleep behaviour and existing manual/timer controls must be respected. Native manual override takes precedence; do not repeatedly toggle uncertain IR states. Do not start a fan in unsafe conditions, use it to substitute for Pet Guard heating/cooling, or claim a fan lowers actual room temperature. A recirculating fan may redistribute heat and improve perceived comfort but is not a heat sink or fresh-air source.

## Acceptance and release gates

- [ ] Prioritized equipment model, including heating/cooling backups and reversible equipment.
- [ ] Separate fault/availability/activity/thermal-effectiveness states, native diagnostic entities and alerts independent of control arming.
- [ ] Fault and restoration detection with bounded grace periods and stale evidence.
- [ ] Explicit notify-only, manual approval and eligible automatic failover policies.
- [ ] Safe inactive/isolation and electrical-capacity checks, all-scope interlocks and no blind retry.
- [ ] Protected backup setpoints and unserved-protection escalation.
- [ ] Verified recovery and failback; never override appliance safety.
- [ ] HA restart and common-mode power/network failure tests; no silent re-arm.
- [ ] Simulated boiler lockout after power restoration, unknown primary state, backup failure, contradictory feedback, unexpected primary restart and failed cooling.
- [ ] Optional fan-only circulation, measured temperature balancing, quiet hours, manual override, occupancy and IR capability validation.
- [ ] No-write Observe regression, no conflicting ownership, no automatic portable heater operation.
- [ ] Physical appliance and manufacturer suitability verification before production enablement.

References: Home Assistant climate entity documentation (https://www.home-assistant.io/integrations/climate); Electrical Safety First portable heater safety (https://www.electricalsafetyfirst.org.uk/safety-advice/products-and-appliances/heating-cooling/portable-heaters/); AHAM space heater safety (https://www.aham.org/AHAM/News/Latest_News/Space_Heater_Safety.aspx); US DOE fan cooling guidance (https://www.energy.gov/energysaver/fans-cooling). These do not validate any particular installation or numeric threshold.
