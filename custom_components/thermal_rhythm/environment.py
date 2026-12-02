"""Outdoor-aware ventilation inference and advisory HVAC selection."""
from collections import deque
from dataclasses import dataclass, field
from math import exp
from .engine import finite_number

@dataclass(frozen=True)
class Ventilation:
    suspected: bool
    reason: str
    drop_c: float | None = None

@dataclass
class VentilationDetector:
    """Distinct timestamped sensor reports only; never assert physical window state."""
    samples: deque = field(default_factory=lambda: deque(maxlen=256))
    started: float | None = None
    trough: float | None = None
    cooldown_until: float = 0
    last_report: float | None = None

    def update(self, now, report, indoor, outdoor, *, cooling_possible=False,
               drop_c=0.8, window_seconds=600, gap_c=5.0, max_seconds=1800):
        now, report, indoor, outdoor, drop_c, window_seconds, gap_c, max_seconds = map(
            finite_number, (now, report, indoor, outdoor, drop_c, window_seconds, gap_c, max_seconds))
        if now is None:
            return Ventilation(False, "invalid_clock")
        if self.started is not None and now-self.started >= (max_seconds or 1800):
            self.started = self.trough = None
            self.samples.clear()
            self.cooldown_until = now + 600
            return Ventilation(False, "maximum_duration")
        valid = (None not in (report, indoor, outdoor, drop_c, window_seconds, gap_c, max_seconds)
                 and 0 <= now-report <= window_seconds and drop_c > 0 and window_seconds >= 120
                 and gap_c > 0 and max_seconds > 0)
        if not valid or cooling_possible:
            self.samples.clear()
            self.started = self.trough = None
            return Ventilation(False, "cooling_possible" if cooling_possible else "insufficient_sensor_data")
        if indoor-outdoor < gap_c:
            self.samples.clear()
            self.started = self.trough = None
            return Ventilation(False, "outdoor_gap_too_small")
        if now < self.cooldown_until:
            return Ventilation(False, "cooldown")
        fresh = self.last_report is None or report > self.last_report
        if fresh:
            self.last_report = report
            self.samples.append((report, indoor))
        while self.samples and self.samples[0][0] < now-window_seconds:
            self.samples.popleft()
        if self.started is not None:
            if fresh:
                self.trough = min(self.trough, indoor)
                if indoor-self.trough >= 0.3:
                    self.started = self.trough = None
                    self.samples.clear()
                    self.cooldown_until = now+600
                    return Ventilation(False, "temperature_recovering")
            return Ventilation(True, "suspected_ventilation")
        if len(self.samples) < 3 or self.samples[-1][0]-self.samples[0][0] < 120:
            return Ventilation(False, "collecting_samples")
        drop = max(t for _,t in list(self.samples)[:-1])-indoor
        if fresh and drop >= drop_c-1e-8:
            self.started, self.trough = now, indoor
            return Ventilation(True, "suspected_ventilation", round(drop,3))
        return Ventilation(False, "no_rapid_drop", round(drop,3))

@dataclass
class OutdoorSeason:
    """Advisory weather preference, time-weighted outdoor smoothing and hysteresis."""
    average: float | None = None
    updated: float | None = None
    previous: float | None = None
    preference: str = "transition"

    def update(self, now, outdoor, *, heat_below=15.0, cool_above=22.0):
        now, outdoor, heat_below, cool_above = map(finite_number,(now,outdoor,heat_below,cool_above))
        if None in (now,outdoor,heat_below,cool_above) or cool_above-heat_below < 4:
            self.average = self.updated = self.previous = None
            self.preference = "transition"
            return "unknown"
        if self.updated is None or now < self.updated or now-self.updated > 7200:
            self.average = outdoor
            self.preference = "transition"
        else:
            alpha = 1-exp(-(now-self.updated)/21600)
            self.average += alpha*(self.previous-self.average)
        self.updated, self.previous = now, outdoor
        if self.average <= heat_below:
            self.preference = "winter"
        elif self.average >= cool_above:
            self.preference = "summer"
        elif self.preference == "winter" and self.average >= heat_below+2:
            self.preference = "transition"
        elif self.preference == "summer" and self.average <= cool_above-2:
            self.preference = "transition"
        return self.preference

@dataclass(frozen=True)
class HVACAdvice:
    mode: str
    reason: str

def advise_hvac(indoor, heat_target, cool_target, season, *, deadband=2.0,
                tolerance=0.3, seasonal_margin=0.5, protected_min=None, protected_max=None,
                ventilating=False):
    """Single advisory mode. Actual changeover requires a shared actuator interlock."""
    indoor, heat_target, cool_target, deadband, tolerance, seasonal_margin = map(
        finite_number,(indoor,heat_target,cool_target,deadband,tolerance,seasonal_margin))
    if None in (indoor,heat_target,cool_target,deadband,tolerance,seasonal_margin) or deadband <= 0 or tolerance < 0 or seasonal_margin < 0 or cool_target-heat_target < deadband:
        return HVACAdvice("idle","invalid_comfort_band")
    if season == "off":
        return HVACAdvice("idle","season_disabled")
    if season not in ("winter","summer","transition"):
        return HVACAdvice("idle","season_unknown")
    if protected_min is not None or protected_max is not None:
        lo,hi = map(finite_number,(protected_min,protected_max))
        if lo is None or hi is None or lo >= hi:
            return HVACAdvice("idle","invalid_protection")
        if indoor < lo:
            return HVACAdvice("heat","protected_low")
        if indoor > hi:
            return HVACAdvice("cool","protected_high")
    if ventilating:
        return HVACAdvice("idle","ventilation")
    heat_margin = tolerance + (seasonal_margin if season == "summer" else 0)
    cool_margin = tolerance + (seasonal_margin if season == "winter" else 0)
    if indoor < heat_target-heat_margin:
        return HVACAdvice("heat","indoor_heat_demand")
    if indoor > cool_target+cool_margin:
        return HVACAdvice("cool","indoor_cool_demand")
    if indoor < heat_target-tolerance or indoor > cool_target+tolerance:
        return HVACAdvice("idle","opposite_season_margin")
    return HVACAdvice("idle","comfort_band")

def heating_peer_clear(mode, action=None):
    """No new heat setpoint when an explicitly paired cooling device is not reported off."""
    return mode == "off" and action in (None,"off","idle")
