# AGENTS.md — Thermal Rhythm engineering contract

Scope: the entire repository, including code, tests, CI, frontend, documentation and release metadata. Read this file before planning or editing. Apply more specific instructions only within their scope; they must not weaken these safety and preservation requirements. Explicit maintainer-approved changes to requirements are allowed, but do not infer approval for a redesign from a bug report or milestone request.

## 1. Preserve working behaviour (mandatory)

- Treat the existing implementation as the baseline, not disposable scaffolding. Fix the smallest responsible layer. A defect in the UI is not a reason to rewrite the engine; a defect in a device adapter is not a reason to replace the policy or dashboard.
- Before edits, inspect the current branch HEAD, relevant source and tests, latest CI results, documented requirements, and last known-good implementation. Record the baseline commit and distinguish pre-existing failures from regressions. Read actual files; do not rely solely on memory, summaries or previous assistant claims.
- Trace the affected paths from inputs through policy, ownership/authorization, dispatch, acknowledgement, persistence and user-visible output as applicable. Search all consumers of anything being changed (imports, config/options, entities, service calls, WebSocket commands, frontend, storage, migrations, tests, docs).
- Make a focused, reviewable change. Reuse existing helpers and interfaces; extend through the established adapters. Do not replace whole files, reformat unrelated code, change algorithms, rename symbols, restructure packages, add dependencies or remove features merely for style or convenience.
- A broad refactor, architectural replacement, changed safety contract, incompatible interface, or dashboard redesign requires a separate proposal, impact analysis, regression plan and explicit maintainer approval before implementation. Stop and explain if a minimal fix cannot safely satisfy the task. This does not prohibit a necessary focused security or correctness fix; document its impact.
- Preserve user and contributor changes. Never reset, revert, force-push, overwrite a changed branch, or delete unrelated files. Review the diff against the baseline. Use small atomic commits, and a checked branch head / fast-forward update. On concurrent changes, reread and reconcile rather than overwrite.
- Do not silently drop previously agreed functionality to get a new feature or green CI. Track unfinished requirements explicitly in the roadmap and applicable parity/acceptance documents.

## 2. Source of truth and component boundaries

Read README.md, docs/ARCHITECTURE.md, docs/ROADMAP.md, docs/RELIABILITY.md and the relevant feature documents. Some architectural documents describe early milestones; reconcile with current code, tests and later explicit requirements. Do not mistake a development implementation for production acceptance. Report contradictions rather than silently choose a new contract.

All integration paths below are relative to custom_components/thermal_rhythm/:
- Pure decision/policy: engine.py, heating.py, rhythm.py, advanced.py, environment.py, coordination.py, resilience.py, manual.py, circulation.py, trv.py, incidents.py, curve_editor.py. Keep computation deterministic and testable; no device dispatch in pure functions.
- HA lifecycle and arbitration: __init__.py, controller.py, coordinated.py, policy_inputs.py, master.py. Preserve the authoritative ownership and permission gates; do not create an alternate actuator path.
- Equipment/feature adapters: compatibility.py, health.py, failover.py, trv_adapter.py, fan_adapter.py, manual_adapter.py, incident_adapter.py. Isolate hardware-specific behaviour behind verified capabilities and explicit opt-in.
- Configuration and migration: const.py, config_flow.py, migration.py, dependency_audit.py, manifest.json, strings.json, translations/. Maintain compatibility and native HA validation.
- Native interfaces: sensor.py, binary_sensor.py, switch.py, button.py, number.py, dashboard.py, panel.py, frontend.js. UI consumes existing authoritative state; do not duplicate or bypass climate policy in JavaScript.

Use the actual current implementation if this map changes; update the map only when an approved architectural change makes it obsolete.

## 3. Non-negotiable safety and ownership

- Observe is default and must never send equipment commands. Existing diagnostics and explicitly configured notification delivery are separate from actuation. No hidden arming on setup, import, reload, master ON, UI edits or recovery. Restart is disarmed by default. The maintainer-approved Checkpoint 1 exception is opt-in clean-shutdown restoration for an already explicitly armed, supported standalone zone, with one-use storage, unchanged configuration/dependencies, fresh matching equipment evidence and all normal arm/dispatch guards. No replay of an uncertain command. The separately authorized stationary-heater recovery remains its own constrained exception.
- Global master OFF is a persistent pause of automatic control, not an appliance power switch. Close permission before asynchronous work; disarm zones, revoke pending authorizations, and retain monitoring. Only best-effort safe shutdown of previously owned circulation fans is an established cleanup exception. Never claim an already dispatched command can be recalled.
- Enforce one active writer per claimed device/helper. Check global permission, armed state, capability, ownership and relevant safety conditions at dispatch, including after awaits. Compatibility mode must leave downstream physical equipment control to the verified controller. No competing AHC automation or unverified actuator path.
- Preserve heating/cooling mutual exclusion, confirmed-off/physical evidence, break-before-make, deadband and inward device quantization, compressor dwell, native appliance protections and backup isolation. Never infer physical safety from a successful HA service call or assumed IR state. No direct boiler/relay or arbitrary portable heater activation.
- Preserve Pet Guard, protected Eco, independent monitoring, window/ventilation behaviour, explicit shutdown and failover authorization. Unknown, stale, inconsistent or missing safety inputs fail closed. No auto-start of a backup without existing verified interlock, authorization, power and capability requirements. Setpoint protection does not guarantee room temperature.
- Preserve temporary manual override and expiry semantics for verified equipment; do not treat every external change as human intent. Keep pending acknowledgement, bounded rate limits/timeouts, conflict detection, no blind retries, and explicit rearm. Do not add a competing schedule or override path.
- No blind toggles (including IR), guessed vendor commands, unsafe raw device control, or arbitrary imported YAML actions/templates. Auxiliary calibration, valve exercise and fan controls retain documented restrictions and independent safety. Do not relax safeguards solely to improve convenience or pass tests.
- Report failure, uncertainty and required intervention honestly. Never claim physical confirmation or guaranteed remote alert delivery.

## 4. Stable interfaces, migrations and UX

- Preserve integration domain thermal_rhythm, existing entity unique IDs, user-renamed entity IDs, config entry fields/defaults, storage keys/schema, services, WebSocket contracts, frontend resource aliases and documented behaviour. Do not regenerate identities to fix missing entities.
- Use native HA APIs and registries; never edit HA .storage directly. Resolve actual entity IDs via the registry rather than guessing names. For an incompatible schema, add a versioned, idempotent migration, retain old data, test upgrades and rollback, and document the impact before approval. Preserve existing config when editing a section.
- AHC import is Observe-only, with pinned upstream inventory, review of unmapped inputs and reversible local snapshot. Do not automatically disable/delete external controllers or claim parity from partial mappings. Audit consumers and ownership; preserve user history, helpers, dashboards, automations, scripts, scenes, voice exposure and vendor integrations.
- Household dashboard: current temperature, desired temperature, plain-language status, straightforward adjustment/resume, visible global pause, and clear problems. Keep technical configuration in the separate admin panel. Do not add direct unguarded equipment commands to the everyday view. Show only supported/configured features. Distinguish pause from physical OFF. Verify ordinary-user permissions, mobile layout, accessibility and understandable labels; preserve user customizations and existing dashboards. Create only explicitly authorized new dashboard(s), never overwrite or delete existing ones silently.
- Notifications: normal operation silent by default; opt-in existing HA Companion/Telegram destinations, confirmed incidents, severity routing, deduplication, quiet hours, escalation, recovery and persistence. Preserve independent asynchronous bounded delivery; notification failures must not block control. No equipment activation from push actions. Do not send live test notifications without explicit approval of destinations.
- No runtime monkey patching: never replace HA/vendor classes, methods, services, modules or frontend prototypes to obtain functionality. Do not put mock/test-specific fail-open paths into production. Use supported APIs and native entities, explicit capability checks and fail-closed ownership. Keep test mocks confined to tests; run tools/check_production.py and inspect its limitations.
- Keep local-first architecture; no external telemetry, new external services, separate updater or embedded secrets/private household data. Keep manufacturer integrations intact. Do not add unnecessary dependencies or change supported HA version without approval.

## 5. Required engineering workflow

1. **Baseline**: read relevant files and current CI; identify affected contracts, existing tests and known failures. State what will remain unchanged.
2. **Plan**: identify root cause or minimal feature seam; list intended files and risks. For high-risk changes, enumerate authorization, lifecycle, persistence and failure paths before editing. Request approval for broad/incompatible changes.
3. **Implement**: make a surgical patch, update relevant tests and documentation; verify syntax, names, imports, IDs, options/defaults, translation parity, manifest, frontend references and supported HA APIs. If using scripted replacements, check that each expected match exists exactly where intended; reread the resulting diff.
4. **Validate**: reproduce defects with a focused test, then run regression and relevant integration tests. Keep existing test assertions; changes to expected behaviour require explicit requirement justification. Never remove/skip tests, weaken assertions, mock away the actual failing boundary, disable safety checks or mark a failing job successful to obtain green CI.
5. **Review and commit**: inspect changed files and unrelated diff, compare against baseline, confirm no unintended removals or changed safety semantics. Commit narrowly with meaningful message and safe branch update. Verify resulting branch, commit and CI. If blocked, record exact error, completed checks and remaining work; no invented results or promises of later delivery.

## 6. Validation and acceptance gates

Use .github/workflows/validate.yml as the executable CI contract. At the v0.7 baseline, Python 3.14 and HA 2026.11.0 are pinned; confirm current pins before running. Run from repository root in an isolated environment:

```sh
python -m compileall -q custom_components tests tests_ha tests_runtime
node --check custom_components/thermal_rhythm/frontend.js
python -m unittest discover -s tests -v
python -m unittest discover -s tests_ha -v
python -m pytest tests_runtime -v
```

Install the HA, official pytest-homeassistant and matching frontend dependencies from the current workflow for HA tests. Validate JSON metadata/translations, Hassfest and HACS checks. Keep pinned test environment compatible with the supported HA release. Do not bypass repository metadata failures or assume scheduled/in-progress CI passed.

Minimum test coverage by changed area:
- Policy: nominal, boundary, invalid/stale inputs, protection limits, Celsius/Fahrenheit, time/calendar/DST as relevant.
- Actuation: Observe no writes, explicit arm, master pause including in-flight requests, overlapping ownership, feedback/timeout/manual conflict, mode change/interlock, failure/recovery and restart/reload.
- Persistence/config: defaults, existing entries/options, stable IDs, import/rollback, invalid/corrupt storage, unload cleanup and reload behaviour.
- UI/API: native entity linkage, permission checks, no unintended commands, existing dashboard preservation, stale edits, browser/mobile/household acceptance.
- Notifications: deduplication, escalation, quiet hours, acknowledgement/snooze, recovery, storage/transport failures and no control-loop blocking.

A test suite using fake devices or mocked states is not physical validation. HA imports are not runtime validation; a WebSocket test is not a rendered-browser test. Report each separately. State exact tested commit, commands/job links, counts when available, pass/fail/pending, pre-existing failures and outstanding manual/device acceptance.

## 7. Release and production boundaries

- Follow milestone order and explicit acceptance gates in docs/ROADMAP.md. Do not advance version, publish a release, tag, change distribution channel, or declare a milestone accepted merely because code is committed. A documentation-only change does not require a version bump.
- No production HA installation before v1.0; even at v1.0 first installation requires explicit maintainer approval, backup, dependency review, reversible migration, initial Observe comparison, verified hardware tests and a separate activation decision. Do not modify a live HA system, automation, dashboard, thermostat or credentials as part of repository work.
- Future production changes: prefer HA MCP when available; identify immutable IDs and all consumers, compare last known-good state, prepare rollback, obtain approval for live writes, and reread/verify after the change. Never delete working AHC or device integrations before migration acceptance.
- Use native Marketplace/HACS version/update lifecycle, not self-update code. Keep matching manifest and release metadata. Do not submit to catalog before acceptance.
- Preserve MIT licensing; record provenance and verify licenses before incorporating third-party code. Never publish personal household data or test credentials.

## 8. Required handoff

For each change, report the baseline and resulting commit, what changed and why, what was intentionally preserved, verified test outcomes, open failures or limitations, and rollback/next acceptance step. Disclose assumptions and decisions made without explicit guidance. Do not say "complete", "safe", "compatible" or "production-ready" beyond the verified evidence.

When uncertain: prefer a small reversible change, preserve existing working behaviour, and surface the uncertainty.

The v0.9 extensions follow the same boundaries: activation.py and shared_heat.py are pure demand-policy helpers; number.py delegates to manual_adapter.py; notification_preferences.py and notification_batch.py are notification-only. Never add climate dispatch to these UI or notification paths.
