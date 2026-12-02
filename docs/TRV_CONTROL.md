# TRV control (v0.5.1, experimental)

All auxiliary operations are opt-in. Observe calculates recommendations without equipment commands. Native calibration, native valve requests and native scheduled exercise are mutually exclusive in this development version; they are restricted to heating-only Standalone without backups. Never select a boiler, relay, reset button, or an arbitrary power actuator. A local thermostat must retain independent temperature, frost and overheat protection. Disarming is not physical restoration of a previous valve or offset setting; the equipment must have a verified local fallback.

## Calibration

Generic compensation adjusts the target by the bounded difference between thermostat and independent room temperature. Native offset calibration instead requires an explicitly selected number entity in °C or K difference, verified sign, corrected temperature reporting and native range/increment. Only one pending command; no blind retries. Fresh independent reports and a configurable interval are required before additional correction. External changes or missing acknowledgements disarm. The same heating target guard serializes auxiliary commands. Verify the exact manufacturer's semantics; no automatic vendor discovery.

## Valve positioning

Regular (linear), optimistic (quadratic) and pessimistic (square-root) recommendation curves use the deficit, configurable full-opening difference, maximum and increment. Optional native requests require a verified percentage number entity, minimum zero and supported device grid, local thermostat priority and safe native fallback. The main setpoint must be acknowledged first. Requests respect protected limits and do not imply physical valve position. Loss of control or communications may leave a previous request in the device; physical protection must not depend on HA. Native valve requests are not available in combined, reversible, backup or Compatibility modes.

## Maintenance

A weekly maintenance-due binary sensor can trigger local reminders. Optional automatic exercise is limited to a documented manufacturer-native, self-terminating valve-exercise button which cannot start the boiler or bypass local safety. It requires explicitly armed heating-only control, normal independent temperature, valid policy and no pending command, ventilation or competing cooling. It never uses a generic forced-open cycle. An attempt is persisted before dispatch, once per local ISO week; an uncertain result is not retried. A persistent quiet-until timestamp prevents rearming during the exercise window after reload/restart. Button dispatch is not physical exercise confirmation. If the device offers no suitable native exercise function, use its own built-in maintenance or the reminder only.

Physical compatibility and safety remain v0.7–v1.0 acceptance gates.
