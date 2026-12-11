# Release acceptance and historical evidence

Thermal Rhythm is distributed as a stable release and is in use with a real installation. The milestone records below are historical; they do not establish compatibility with every appliance or installation. Review the applicable verification steps and limitations for your own equipment.

## Verified baseline

Commit [f5570eab](https://github.com/ArrowSK/Thermal-Rhythm/commit/f5570eab76c994e5943fd7867a265cbb5f7c6c90), [CI run 46903824024](https://github.com/ArrowSK/Thermal-Rhythm/actions/runs/46903824024): 103 pure tests, 67 simulated HA tests, 5 real HA fixture tests, JavaScript and Hassfest passed. HACS failed only missing topics at the time of that run. Repository topics have subsequently been populated; rerun validation. The runtime tests use simulated equipment within actual HA infrastructure, not physical devices.

The final v0.8 baseline, [a88fd67](https://github.com/ArrowSK/Thermal-Rhythm/commit/a88fd6710c65dd27f53977e00550b0ef59051d2d), passed all five jobs in [run 46912363393](https://github.com/ArrowSK/Thermal-Rhythm/actions/runs/46912363393): 104 unit, 67 simulated HA and 7 real HA fixture tests, documentation/benchmark, Hassfest and HACS 10/10. The earlier topics failure is resolved. The candidate must be checked on its exact new commit.

## Gates

| Gate | State / evidence needed |
|---|---|
| v0.8 readable user and technical documentation | New user guide, preparation, migration, troubleshooting, settings and security guides; review links and coverage. |
| v0.8 source security review and regression tests | Targeted review and import/editor tests added; broader audit and dependencies remain open. |
| v0.8 localization | English consistency review; other languages and frontend translation architecture remain open. |
| v0.8 performance | [Reproducible pure-engine benchmark](PERFORMANCE.md); actual Pi4 CPU, RAM, event throughput, storage and long-run measurements outstanding. |
| CI for exact candidate | All current Validate and Security audit jobs, including HACS, must pass. Record exact commit and results; no skipped checks. |
| Shared equipment | Duplicate ownership is blocked. Opt-in one-boiler room-demand aggregation implemented for verified heating-only topology; physical zoning acceptance pending. See [shared heating](SHARED_HEATING.md). |
| Migration | Pinned AHC inputs reviewed; actual controller integration, backup, Observe comparison, dependency audit and rollback tested. |
| Household UX | Ordinary user can adjust temperature, understand temporary hold, pause and resume unaided. Mobile/browser, accessibility and permission checks. |
| Runtime reliability | Restart persistence, reload/unload, failed command, stale sensors, backup transfer, delivery and long-duration tests. |
| Physical compatibility | Verify native mode and setpoint changes, wall dial, device feedback, compressor dwell, off confirmation, independent safety, fault/restore and backup hardware. |
| Documentation accuracy | All limits exposed; example temperatures not universal safety advice. |
| v0.9 | Historical gate: isolated candidate, full regression, rollback and security review. This row's original no-install restriction has been superseded for explicitly approved Observe monitoring. |
| v1.0 | Explicit approval, backup and Observe comparison; verified equipment trial and a separate decision before activation. Native release/update validation and catalogue submission after acceptance. |

Do not publish if any unresolved issue can undermine safe equipment operation. Document remaining non-safety feature gaps and obtain explicit agreement before changing release scope.

## Candidate checklist

Use [RELEASE_CANDIDATE.md](RELEASE_CANDIDATE.md) for the isolated validation and proposed first-install/rollback procedure. No software test substitutes for physical-device acceptance. Do not equate v0.9 development with release approval.

## Functional follow-up

Baseline [248720d](https://github.com/ArrowSK/Thermal-Rhythm/commit/248720d89c00d0bc2c5f755d63aa4a260e5e9193) passed all five jobs ([CI](https://github.com/ArrowSK/Thermal-Rhythm/actions/runs/46928565507)). Follow-up commits add guarded coordinated target requests, destination preferences, optional notification grouping and activation thresholds. See [code review](CODE_REVIEW.md), [manual override](MANUAL_OVERRIDE.md) and [notifications](DASHBOARD_NOTIFICATIONS.md). Verify the exact final commit before acceptance. Remaining AHC differences are recorded in [the inventory](AHC_PARITY.md); external helper synchronization, arbitrary imported actions and unsafe/unverified equipment paths are not silently enabled. Actual physical device, installed AHC and household acceptance remain required.

## Checkpoints 1–4 — historical candidate

The three implementation checkpoints are reviewed as stacked changes; their exact implementation baseline and verified CI counts are recorded in [Production validation](PRODUCTION_VALIDATION.md). Checkpoint 4 defines the 28-scenario traceability and staged acceptance procedure, including separate simulated, Observe and supervised physical evidence, AHC comparison, rollback and explicit authorization gates. The protocol did not record household end-to-end results for that historical baseline. Do not infer production acceptance from the older historical milestone counts above or the newer successful CI alone.
