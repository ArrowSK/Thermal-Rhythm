"""Repeatable pure-engine workload; not a measurement of HA or Raspberry Pi."""
from datetime import datetime, time, timedelta
from statistics import median
from time import perf_counter
from tracemalloc import start, stop, get_traced_memory
from custom_components.thermal_rhythm.rhythm import smooth_target, protected_target
from custom_components.thermal_rhythm.coordination import demand

ITERATIONS = 10000

def workload():
    base = datetime(2026, 12, 2)
    checksum = 0.0
    for i in range(ITERATIONS):
        now = base + timedelta(minutes=i % 1440)
        heat = smooth_target(now, 22, 20, time(7), time(23), 90, 120)
        cool = smooth_target(now, 26, 24, time(7), time(23), 90, 120, cooling=True)
        target = protected_target(heat, 5, 35, .5, lower=19.5, upper=27).target
        assert target is not None
        demand(21 + i % 4, heat, cool, "transition")
        checksum += target
    return checksum

def main():
    workload()
    samples = []
    for _ in range(3):
        before = perf_counter()
        checksum = workload()
        samples.append(perf_counter() - before)
    start()
    workload()
    _, peak = get_traced_memory()
    stop()
    print(f"Pure engine: {ITERATIONS} evaluations per run; median {median(samples):.3f}s; "
          f"{median(samples) / ITERATIONS * 1000:.4f}ms/evaluation; "
          f"peak traced Python allocation {peak / 1024:.1f} KiB; checksum {checksum:.1f}")
    print("Not HA event-loop, device, whole-process memory or Pi performance.")

if __name__ == "__main__":
    main()
