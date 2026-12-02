# Code review — v0.9 follow-up

Baseline: [725a58a](https://github.com/ArrowSK/Thermal-Rhythm/commit/725a58a3c1bbc8f5c458c295926aed880dcf8c4b), [passing CI](https://github.com/ArrowSK/Thermal-Rhythm/actions/runs/46925494773). Review focused on control paths, compatibility, import, persistence, dependency discovery, and signs of runtime monkey patching. This is a targeted source review plus automated tests, not an independent exhaustive audit.

## Findings and changes

| Finding | Resolution |
|---|---|
| Ownership check returned no conflict when HA's registry was absent (a test-double shortcut) | Missing or unreadable registry now fails closed. Test fixtures provide an explicit registry. |
| Dynamic discovery of HA automation/script reference function names | Use explicitly imported entity/device/area/label reference functions verified in HA 2026.11.0. Missing indexes remain visible. Reference discovery remains incomplete. |
| Incident reset used direct instance dictionary replacement | Explicit state reset; no direct object-internal mutation. |
| Corrupt notification delivery revision could break comparison | Validate persisted revision on load. |
| AHC input IDs accepted loose dotted strings and wrong domains | Validate entity ID syntax and mapped native selector domains; duplicate lists are not imported. |
| Shared heating previously unavailable | Add an opt-in room-demand aggregator feeding the existing single-writer coordinator; no room thermostat writes. |
| Shared monitoring and failure assessment | Track all room evidence independently of suspended policy and evaluate failed starts from aggregate demand, not just the reference room. |
| Missing ordinary AHC-style heating controls | Native guarded demand control, away shutdown, window setback, startup grace, independent calibration gate. |

No production runtime replacement of HA/vendor classes, methods, services, module registry or JavaScript prototypes was identified by the reviewed mutation scan. Legitimate unit-test mocks remain in test code. The local YAML SafeLoader subclass registers its own constructor, not a patch to the global loader. HA entity registration, integration-owned state and service calls use established interfaces. The coordinator's internal helper calls are within this integration, not vendor monkey patches.

`python tools/check_production.py` now runs in CI and rejects common production test imports, dynamic mutation/evaluation, direct object internals, imported-object assignment and frontend prototype mutation patterns. This is a conservative static guard, not a formal proof that every future patch is safe. AGENTS.md also prohibits runtime monkey patching and test-only fail-open paths.

## Open limitations

The dependency audit cannot enumerate indirect/template writers, vendor apps and all voice/dashboard consumers. Shared boiler aggregation is restricted to the verified topology described in [SHARED_HEATING.md](SHARED_HEATING.md); it is not universal hydraulic zoning. Full AHC semantic parity remains incomplete: see [AHC_PARITY.md](AHC_PARITY.md). Guarded coordinated heating/cooling requests, per-recipient preferences, opt-in noncritical grouping and optional AHC-style activation thresholds are implemented in follow-up commits. Native number service permissions and stable IDs are covered by the HA fixture suite. Critical notifications bypass grouping; no global suppression or guarantee of immediate delivery. Unsupported topologies remain unavailable rather than invoking a second writer. Actual device feedback, physical safety, installed controller compatibility, user experience, long-run Pi resource use and dependency vulnerability review are still separate release gates. Do not represent a source scan as a guarantee or test mocks as physical-device evidence.

## Follow-up production review

New number entities delegate to the integration-owned manual-hold adapter. Requests do not dispatch climate services; validation uses a copied hold and the same coordinator calculation. Notification aggregation owns its own bounded asynchronous queue and calls only existing verified HA notification routes. Activation thresholds are pure restrictions on existing demand. The production hygiene guard now checks nested imported-object mutations, dynamic mutation methods and module registry updates; self-tests exercise detection. No vendor/HA methods, classes, registries or prototypes are replaced at runtime by these extensions. Tests use mocks in test directories only. Physical and browser acceptance remain separate.
