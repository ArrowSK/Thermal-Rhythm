# Performance and resource use

Thermal Rhythm is intended to run locally on ordinary HA hardware, including Raspberry Pi. There is no separate runtime or cloud polling service. A configured zone reacts to selected HA state changes and also evaluates on a 30-second interval. Device commands are rate-limited; notifications use a separate coalescing worker.

## Reproducible benchmark

From the repository root, run `python -m tools.benchmark_engine`. It evaluates daily heating/cooling curves, protection rounding and HVAC demand 10,000 times per run, warms up first, reports the median of three timed runs, and measures peak traced allocations separately. The workload is deterministic. The validation workflow records results; it imposes no arbitrary machine-dependent timing threshold.

The same command also times ten continuous-curve previews with 100 weekly rules. This exercises an intentionally complex schedule separately from the ordinary decision workload.

These numbers measure only the pure decision functions, not HA event processing, total resident memory, storage writes, rendering or network latency. Do not extrapolate them into a Pi resource estimate.

## Representative runtime acceptance

In an isolated HA installation on representative hardware, record a baseline before enabling the integration. Compare one, five and ten configured zones in Observe, then authorized simulated controls. Include bursts of sensor reports, normal 30-second evaluation, unavailable devices, notification timeouts and reload/unload. Measure CPU, resident memory, event-loop latency, evaluation rate, storage write frequency and growth over at least 24 hours. Test whether faults or notification delays impair normal HA response. Repeat on the intended hardware (including Pi4 if supported). Compare results with baseline and document limitations before choosing a supported capacity.

No Pi4 or long-duration whole-HA performance claim has been verified. CI runner measurements are development evidence only.
