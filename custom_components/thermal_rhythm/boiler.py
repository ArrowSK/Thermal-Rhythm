"""Small room-setpoint corrections. No burner, relay or service access."""
from collections import deque
from statistics import median

from .engine import finite_number

COMFORT = ("comfort_schedule", "adaptive_rhythm", "forced_comfort", "party")


def setup_error(options):
    if not options.get("modulating_boiler"):
        return None
    if not options.get("room_temperature_entity"):
        return "boiler_room_required"
    if (options["modulating_boiler"] is not True
            or options.get("equipment_mode") not in ("heating", "combined")
            or options.get("control_mode", "observe") not in ("observe", "standalone")
            or options.get("additional_heating_entities") or options.get("shared_heat_room_entities")
            or options.get("heating_demand_control") or options.get("valve_control")
            or options.get("maintenance_native")
            or options.get("equipment_mode") == "heating" and options.get("backup_heat_entity")):
        return "boiler_scope"
    if options.get("responsive_offset_c") or options.get("calibration_mode", "off") != "off":
        return "boiler_offset"
    return None


class BoilerTrim:
    """Track independent reports, never count repeated evaluations as new evidence."""

    def __init__(self):
        self.last_change = float("-inf")
        self.reset()

    def reset(self):
        self.samples = deque(maxlen=360)
        self.source = self.base = self.report = self.filtered = None
        self.direction = self.since = self.offset = 0
        self.confirmed = self.retaining = False

    def update(self, now, source, report, room, base):
        if not source or any(finite_number(x) is None for x in (now, report, room, base)):
            self.reset()
            return 0
        if (source != self.source or base != self.base or
                self.report is not None and report < self.report):
            self.reset()
            self.source, self.base = source, base
        while self.samples and now - self.samples[0][0] > 180:
            self.samples.popleft()
        if report != self.report:
            self.samples.append((now, room))
            self.report = report
        if not self.samples:
            self.direction = 0
            self.confirmed = False
            self.filtered = None
            return self.offset
        self.filtered = median(x for _, x in self.samples)
        error = round(base - self.filtered, 6)
        direction = 1 if error > 0.3 else -1 if error < -0.3 else 0
        if direction != self.direction:
            self.direction, self.since = direction, now
        self.confirmed = (now - self.since >= 180 and self.samples[-1][0] >= self.since + 180)
        latest = round(base - room, 6)
        agrees = direction == (1 if latest > 0.3 else -1 if latest < -0.3 else 0)
        if self.confirmed and agrees and now - self.last_change >= 600:
            # At most half a degree from the schedule. Return through zero.
            desired = direction * 0.5
            if desired != self.offset:
                self.offset = 0 if self.offset else desired
                self.last_change = now
        return self.offset


class HeatingPeriods:
    """Count complete reported heating periods only, ignoring gaps and partial runs."""

    def __init__(self):
        self.previous = self.started = self.last = None
        self.completed = self.short = 0

    def observe(self, action, now):
        if self.last is not None and not 0 <= now - self.last <= 90:
            self.previous = self.started = None
        self.last = now
        if action not in ("heating", "idle", "off"):
            self.previous = self.started = None
            return {}
        if action == "heating":
            if self.previous in ("idle", "off"):
                self.started = now
        elif self.started is not None:
            self.completed += 1
            self.short += int(now - self.started < 300)
            self.started = None
        self.previous = action
        return {"periods": self.completed, "under_5_min": self.short}
