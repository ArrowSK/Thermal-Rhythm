# Community release checklist

This checklist tracks the community-readiness review for the 0.9 series. A checked item must identify its evidence; simulated tests do not establish physical-device safety. Monitoring and automatic equipment control have separate acceptance gates. Existing user settings and devices must be preserved.

## Curve and schedule

- [x] Include exact additional point times in preview samples; unit test covers a point at 12:07.
- [x] Blend weekly-rule changes and midnight reset in continuous mode; pure-engine and HA adapter tests cover the boundary without actuator calls.
- [ ] Verify continuous transitions and weekly adjustments over midnight, week changes, DST and dynamic helpers, including actual HA runtime. Pure-engine tests cover elapsed-time interpolation through the Budapest DST gap and fold; full HA runtime and rendered chart checks remain open.
- [ ] Confirm preview and runtime parity, exact point rendering, error feedback, and saved/unsaved state on desktop, touch and assistive technology.
- [ ] Test safe schedule editing while monitoring and define a guarded edit-and-apply workflow for armed zones.
- [ ] Verify existing timed schedules, upgrades, concurrent edits, reloads and rollback.

## Setup and equipment

- [x] Provide a monitoring-only primary-device replacement flow; HA tests cover identity preservation, duplicate ownership, stale forms and no climate commands.
- [x] Refresh managed views on replacement while preserving customized views; HA dashboard test covers both.
- [ ] Make primary device selection, changing equipment and creation of independent zones discoverable.
- [ ] Explain the distinction between independent boilers, a shared boiler and grouped equipment; verify ownership enforcement.
- [ ] Test reported and user-entered temperature steps, sensor failures and supported equipment capabilities.
- [ ] Reduce first-run setup and explain feature-specific verification before broad release.
- [ ] Publish a compatibility and topology matrix with measured device results.

## Validation and release

- [x] Delete a removed zone's integration-owned manual, maintenance and incident state while retaining another zone's state; HA lifecycle test.
- [x] Provide allowlisted diagnostics without entity names, identifiers, occupancy data or temperatures; HA runtime test passed in [validation run 47117072765](https://github.com/ArrowSK/Thermal-Rhythm/actions/runs/47117072765) for commit be4520a.
- [x] Add a reproducible complex-schedule benchmark; this is not a measurement of HA event-loop or Pi performance.
- [ ] Test monitoring in independent households and compare actual measurements and recommendations.
- [ ] Measure long-run CPU, memory, event-loop and storage impact on supported hardware including a Pi 4.
- [ ] Test user permissions, privacy-conscious diagnostics, accessibility and localization, including configured temperature units. The schedule editor has automated Celsius and Fahrenheit checks; setup and advanced options still use Celsius and broader localization remains open.
- [ ] Test upgrade, rollback and removal of integration-owned resources while preserving user customizations.
- [ ] Verify CI, security checks, documentation and supported versions for the exact release commit.
- [ ] Verify actual equipment commands, feedback, failures and safety mechanisms on representative physical equipment before declaring automatic control ready.

Version 0.9.15 addressed selected curve, preview and equipment guidance issues. The checklist records that review. For current installation instructions, see [Getting started](GETTING_STARTED.md). Neither HACS listing nor automated tests establish physical device safety.
