# Roadmap

The entries below record historical development milestones and their original gates. Thermal Rhythm is now distributed as a stable release; the historical statements below are not current installation instructions. Equipment-specific validation and remaining feature gaps are documented separately.

- [ ] v0.1 — Integration foundation, pure decision engine, read-only observation, native Marketplace metadata, config flow, tests and CI.
- [ ] v0.2 — Heating control: comfort/eco, schedules, presence, overrides, safe ownership, windows and seasonal behavior.
- [ ] v0.3 — Adaptive temperature curves, dynamic wake/bedtime, Pet Guard lower/upper boundaries, independent temperature monitoring and safety.
- [ ] v0.4 — Optional cooling, shared heat/cool arbiter, outdoor sensor and seasonal policy, break-before-make with confirmed off, deadband, compressor protections, Device Profiles and IR assumptions.
- [ ] v0.4.1 — Equipment resilience: prioritized backup heat/cool, health monitoring, eligible failover, alerting, power restoration and verified failback; no automatic portable heater operation.
- [ ] v0.5 — Version-pinned AHC parity matrix and remaining functionality: proximity, guest/party/force modes, calibration, responsive mode, valve positioning/maintenance, frost protection, custom actions; adapters, migration and rollback.
- [ ] v0.5.1 — Advanced equipment control: calibration, bounded valve requests, native exercise, protected Force Max, external controller adapters and dependency review.
- [ ] v0.6 — Guided UI, basic/advanced settings, zone and curve editors, diagnostics, native entities, accessibility; optional Air Circulation module and configuration.
- [ ] v0.6.1 — Smart Manual Override & Automatic Seasons: verified setpoint recognition, expiry, persistence, release, legacy Winter Mode option and safe arbitration.
- [ ] v0.6.2 — Climate dashboard, global pause and incident notification routing.
- [ ] v0.7 — Integration tests against HA, device simulation, failure handling, multi-zone coordination, compatibility and update/migration tests.
- [ ] v0.8 — Documentation, security, localization, performance, release validation, review.
- [ ] v0.9 — Isolated release-candidate testing and regression/rollback acceptance; no production installation.
- [ ] v1.0 — First approved installation (Observe only initially), native updates, public release and Marketplace catalog submission after acceptance.
- [ ] v2.x — Thermal inertia, forecasts, energy and tariff optimization.

## v0.1 acceptance

Code review, unit tests, HA import smoke check, Hassfest and Marketplace/HACS validation. Passing checks must be verified, not assumed. Catalog admission and a live HA integration test are not part of this milestone.

## v0.2 acceptance

Policy and command-guard tests, HA imports, Hassfest and Marketplace validation. Full HA runtime simulation, external automation discovery, device acknowledgements and recovery testing remain release gates. v0.1 catalogue validation remains open until repository topics pass.

## v0.3 acceptance

Adaptive curve, dated helper, inward quantization, monitoring and simulated adapter tests; HA imports, Hassfest and Marketplace validation. Actual cooling protection is monitoring only until v0.4. No production installation.

### Implementation status

v0.1–v0.6 have development implementations on main as unreleased development milestones. Full acceptance remains open pending all CI checks, including the repository-topic validation, and the later runtime/release gates. Do not equate implementation with catalogue acceptance or install before v1.0.

## v0.3.1 refinement

Optional outdoor-aware ventilation inference, bounded duration, cooldown, physical sensor coexistence, weather preference diagnostics and a heating-write interlock for a paired AC. v0.4 must implement actual cross-device coordination; a write interlock alone cannot stop already operating heating or cooling.

## v0.4 scope and acceptance

Shared-scope cooling/combined/reversible controller; one independent room reference per scope, no separate controller may own the same equipment. Simulated changeover, physical activity proof, compressor timing, protected quantization, profile validation and no-write Observe tests required. Individual room demand aggregation, independently controlled cooling profiles per device, humidity/dry arbitration and physical-device validation remain open for subsequent milestones. No installation before v1.0.

## Additional pre-v1.0 requirements

See [equipment resilience and air circulation](RESILIENCE.md) for the proposed failover and fan design and acceptance checklist. v0.4.1 adds core health diagnostics and a guarded single secondary per heating/cooling role; extended priorities, automatic physical transfer, multi-room aggregation, fan management and full validation remain open. v0.4.1 should extend the coordinator rather than introduce a competing fallback controller. Air Circulation is optional; equipment health and unserved-protection diagnostics are core functionality.

## v0.4.1 acceptance

Verify failure grace, power restoration, notify-only default, manual approval, confirmed isolation, no-start on stale evidence, essential targets, interlock ownership, verified shutdown and manual rearm on recovery. Physical hardware and common-mode failures require later validation; no automatic recovery after HA restart.

## v0.5 implementation and outstanding gates

AHC 5.5.10 inventory, advanced policy inputs, heating-only helper bridge, Observe import and snapshot rollback implemented. The full parity milestone remains open: calibration, valve positioning/liming, native controller adapters, full AHC adjustment semantics, detailed away modes, automatic dependency discovery and end-to-end migration/rollback testing are unresolved. See AHC_PARITY.md. No production installation.

## v0.5.1 implementation and release gates

Generic/native calibration, bounded Force Max, separate away offsets, native valve requests, weekly manufacturer-native exercise and initial dependency discovery are implemented as optional restricted paths. Compatibility adds AHC enabled-automation checks and virtual climate transports for Better Thermostat and Versatile Thermostat. See TRV_CONTROL.md and COMPATIBILITY.md. These are engineering implementations, not verified physical-device compatibility. The remaining AHC semantic differences are explicitly tracked in AHC_PARITY.md; arbitrary imported actions and generic forced-open maintenance are intentionally excluded. Full dependency audit, native third-party runtime tests, physical equipment, migration/rollback tests and all Marketplace validation remain release gates. v0.6 may proceed as development, not as release acceptance. No production installation.

## v0.6 implementation and outstanding gates

Guided setup, section-based settings, local admin zone overview, validated visual base-curve editor, packaged read-only Lovelace card and optional circulation fans have development implementations. See UI_CIRCULATION.md. Custom curve points, full browser/HA runtime validation, localization, per-device fan profiles and multi-room aggregation remain open. No production installation.

## v0.6.1 release gates

Opt-in manual hold implementation and seasonal gate selection; see MANUAL_OVERRIDE.md. Actual wall thermostat propagation, competing writers, HA restart and native seasonal behavior require runtime/device acceptance. No production installation.

## v0.6.2 development implementation

Native global persistent pause gate, household Lovelace dashboard generator, per-zone persistent incident lifecycle, Companion/Telegram routing, local acknowledgement/snooze and tests. Dashboard creation is one explicit administrator action; never overwrite existing dashboards. Full HA runtime, notification delivery, permissions and lifecycle validation remain v0.7 gates. See DASHBOARD_NOTIFICATIONS.md.

## v0.7 reliability and usability

Household interface refinement and fail-closed evaluation/ownership improvements, plus an official HA 2026.11.0 fixture-based runtime test job. See RELIABILITY.md for acceptance and remaining restrictions. Independent zones may coexist; shared equipment across separately controlled scopes is rejected rather than implementing an unsafe demand aggregation shortcut. No production installation.

## v0.8 documentation and security checkpoint

The v0.7 technical suite passed on f5570eab (103 unit, 67 simulated HA, 5 real runtime tests). Topics were corrected after that run. v0.8 adds separate everyday and administrator guides, full options index, security/privacy review, targeted import hardening and runtime editor security tests. See [release acceptance](RELEASE_ACCEPTANCE.md) for evidence and unresolved gates. Do not mark the milestone accepted until its exact CI and remaining checks are verified.

## v0.9 release-candidate checkpoint

Feature freeze: fix verified defects, preserve working behaviour and expand acceptance evidence. The v0.8 baseline passed all five CI jobs on a88fd67. The v0.9 candidate corrects scoped thermal trend direction, keeps critical physical conflicts visible during protection incidents, rejects stale import reviews, prevents old configuration instances from dispatching new commands and pins existing CI actions to the tested revisions. Added real HA import/rollback, permissions, dashboard preservation and storage checks, plus simulated pause and storage-failure regressions. See [release candidate checklist](RELEASE_CANDIDATE.md). Physical compatibility, shared-boiler demand aggregation, household/browser trials, representative hardware performance and end-to-end migration remain open; no production installation or release tag.

## v0.9 follow-up — remaining functional gaps and engineering review

Shared-boiler demand implemented for a verified single-source heating-only topology with read-only local room thermostats. Additional guarded heating demand, away shutdown, fixed window setback, startup grace and independent calibration enable are opt-in. The production hygiene guard is enforced in CI; see [code review](CODE_REVIEW.md) and [AHC inventory](AHC_PARITY.md). Existing engine and single-writer safety contract remain. Residual parity and physical acceptance remain open; no production installation or release tag.

## v0.9 functional completion follow-up

Guarded native temporary-target requests for verified coordinated heating/cooling, per-recipient notification preferences, opt-in related noncritical alert grouping and optional indoor/outdoor activation thresholds are implemented. The original controller, manufacturer integrations and existing configuration remain intact. Critical alerts bypass grouping. Protected and frost demand take precedence over known ordinary threshold restrictions; missing evidence still fails closed, except explicitly configured indoor-only weather fallback in an explicit season. Intentional AHC differences and unsupported physical topologies remain documented. No production installation or release tag.
