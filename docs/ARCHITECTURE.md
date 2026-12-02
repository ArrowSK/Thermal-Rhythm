# Architecture and safety contract

The decision engine is pure Python; the HA adapter reads climate state and publishes recommendations. v0.1 deliberately has no service-call path. Subsequent control adapters must be separate from the decision engine and opt-in per zone.

- Observe is fail-closed: no writes, even on restart, reload, sensor failure or invalid inputs.
- One climate entity per entry at v0.1; broader grouping and shared equipment ownership are future work.
- Preserve existing entity IDs, hardware protections and manufacturer integrations.
- No hidden external dependencies, telemetry, network calls or updater.
- Configuration is versioned via native HA config entries. Store reference temperature in Celsius; evaluate in HA's configured unit.
- Report source availability and decision reason; recommendation is not a measured or applied setpoint.
- Future arbitration must explicitly resolve manual overrides, protection bounds, occupancy, schedules, windows, maintenance and conflicting HVAC modes.
- Unknown capabilities must not be interpreted as permission to actuate.
- Device-specific profiles use supported actions, never blind repeats of toggle-only IR commands.
- No private household data belongs in the public repository.

## Release gate

Pre-1.0 development stays in isolated test environments. Publish/install v1.0 only after agreed AHC parity, migration, rollback, protection, equipment compatibility and UX checks. Use Marketplace's native update lifecycle (manifest version, hacs.json and matching GitHub release). Do not implement self-updating code.
