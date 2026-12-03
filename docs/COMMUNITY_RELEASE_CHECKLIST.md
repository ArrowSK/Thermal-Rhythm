# Community release checklist

This checklist tracks the community-readiness review for the 0.9 series. A checked item must identify its evidence; simulated tests do not establish physical-device safety. Monitoring beta and automatic equipment control have separate acceptance gates. Existing user settings and devices must be preserved.

## Curve and schedule

- [ ] Verify continuous transitions and weekly adjustments over midnight, week changes, DST and dynamic helpers, including actual HA runtime.
- [ ] Confirm preview and runtime parity, exact point rendering, error feedback, and saved/unsaved state on desktop, touch and assistive technology.
- [ ] Test safe schedule editing while monitoring and define a guarded edit-and-apply workflow for armed zones.
- [ ] Verify existing timed schedules, upgrades, concurrent edits, reloads and rollback.

## Setup and equipment

- [ ] Make primary device selection, changing equipment and creation of independent zones discoverable.
- [ ] Explain the distinction between independent boilers, a shared boiler and grouped equipment; verify ownership enforcement.
- [ ] Test reported and user-entered temperature steps, sensor failures and supported equipment capabilities.
- [ ] Reduce first-run setup and explain feature-specific verification before broad release.
- [ ] Publish a compatibility and topology matrix with measured device results.

## Validation and release

- [ ] Test monitoring in independent households and compare actual measurements and recommendations.
- [ ] Measure long-run CPU, memory, event-loop and storage impact on supported hardware including a Pi 4.
- [ ] Test user permissions, privacy-conscious diagnostics, accessibility and localization, including configured temperature units.
- [ ] Test upgrade, rollback and removal of integration-owned resources while preserving user customizations.
- [ ] Verify CI, security checks, documentation and supported versions for the exact release commit.
- [ ] Verify actual equipment commands, feedback, failures and safety mechanisms on representative physical equipment before declaring automatic control ready.

The 0.9.15 work addresses selected curve, preview and equipment-guidance issues. It does not complete these gates. The integration remains a pre-release for monitoring-mode evaluation; do not infer physical-device validation from a successful automated test run.
