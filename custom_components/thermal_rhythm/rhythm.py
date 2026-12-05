"""Pure wall-clock daily rhythm and temperature protection."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import re
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

from .engine import Decision, finite_number, reference_target

@dataclass(frozen=True)
class Anchor:
    """A repeating local time or a date-specific override."""
    clock: time
    day: date | None = None

def parse_anchor(value: str) -> Anchor:
    """Parse HA input_datetime time-only or local date-and-time states."""
    if not isinstance(value, str):
        raise ValueError("Expected local time or date and time")
    if re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", value):
        return Anchor(time.fromisoformat(value))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?", value):
        raise ValueError("Expected local time or date and time")
    stamp = datetime.fromisoformat(value)
    return Anchor(stamp.time(), stamp.date())

def _clock(day, default: time, override: Anchor | None) -> time:
    if override is not None and (override.day is None or override.day == day):
        return override.clock
    return default

def shifted_wake_point(day: date, clock: time, wake: time, override: Anchor | None) -> datetime:
    """Move nearby points with the wake anchor, preserving their relative offset."""
    point=datetime.combine(day,clock)
    usual=datetime.combine(day,wake)
    if override is None or (override.day is not None and override.day!=day):
        return point
    if abs((point-usual).total_seconds())>3600:
        return point
    return point+(datetime.combine(day,override.clock)-usual)

def smooth_target(now: datetime, comfort: float, sleep: float, wake: time,
                  bed: time, rise_minutes: int, fall_minutes: int,
                  wake_override: Anchor | None = None,
                  bed_override: Anchor | None = None, *, cooling: bool = False,
                  extra_points=(), continuous_curve=False,
                  strict_dated_overrides=False) -> float | None:
    """Reach comfort at wake and sleep at bedtime, using smoothstep ramps.

    Calendar anchors use local time; interpolation follows elapsed time across DST.
    A dated helper overrides only its own calendar day; other days use defaults.
    Reject overlapping or non-alternating anchors rather than invent a curve.
    """
    c, s = finite_number(comfort), finite_number(sleep)
    if c is None or s is None or not (5 <= s <= 40 and 5 <= c <= 40 and (cooling or s <= c)):
        return None
    if not 0 <= rise_minutes <= 360 or not 0 <= fall_minutes <= 360:
        return None
    extras = []
    try:
        if not isinstance(extra_points, (list, tuple)) or len(extra_points) > 12:
            return None
        for point in extra_points:
            clock = time.fromisoformat(point["time"])
            value = finite_number(point["cool" if cooling else "heat"])
            duration = point["transition_minutes"]
            if clock.tzinfo is not None or value is None or not 5 <= value <= 40 or type(duration) is not int or not 0 <= duration <= 360:
                return None
            extras.append((clock, value, duration))
    except (KeyError, TypeError, ValueError):
        return None
    # Local anchors are resolved onto an elapsed-time axis. Ambiguous times
    # use their first occurrence; nonexistent times shift forward by the gap.
    # Naive callers retain the original wall-clock behavior.
    local_day=now.date()
    zone=now.tzinfo if now.utcoffset() is not None else None
    def instant(day, clock):
        event=datetime.combine(day,clock)
        return event.replace(tzinfo=zone,fold=0).astimezone(timezone.utc) if zone else event
    if zone:
        now=now.astimezone(timezone.utc)
    else:
        now=now.replace(tzinfo=None)
    events = []
    for offset in range(-2, 3):
        day = local_day + timedelta(days=offset)
        events.extend([
            (instant(day, _clock(day, wake, wake_override)), "wake", c, rise_minutes),
            (instant(day, _clock(day, bed, bed_override)), "bed", s, fall_minutes),
        ])
        for clock,value,duration in extras:
            shifted=shifted_wake_point(day,clock,wake,wake_override)
            events.append((instant(shifted.date(),shifted.time()),"extra",value,duration))
    events.sort(key=lambda event: event[0])
    anchors = [event for event in events if event[1] != "extra"]
    if (any(prev[1] == nxt[1] or nxt[0] <= prev[0] for prev, nxt in zip(anchors, anchors[1:]))
            or any(nxt[0] <= prev[0] for prev, nxt in zip(events, events[1:]))):
        return None
    overlap = any(not (extras and continuous_curve) and nxt[0] - timedelta(minutes=nxt[3]) < prev[0]
                  for prev, nxt in zip(events, events[1:]))
    if overlap:
        # A conflicting one-off alarm must not invalidate an otherwise valid
        # ordinary schedule, including days before and after the alarm.
        if not strict_dated_overrides and any(anchor is not None and anchor.day is not None for anchor in (wake_override, bed_override)):
            return smooth_target(now.astimezone(zone) if zone else now, comfort, sleep, wake, bed,
                rise_minutes, fall_minutes,
                None if wake_override is not None and wake_override.day is not None else wake_override,
                None if bed_override is not None and bed_override.day is not None else bed_override,
                cooling=cooling, extra_points=extra_points, continuous_curve=continuous_curve,
                strict_dated_overrides=True)
        return None
    for prev, nxt in zip(events, events[1:]):
        if prev[0] <= now < nxt[0]:
            if extras and continuous_curve:
                fraction = (now - prev[0]).total_seconds() / (nxt[0] - prev[0]).total_seconds()
                weight = fraction * fraction * (3 - 2 * fraction)
                return prev[2] + (nxt[2] - prev[2]) * weight
            start = nxt[0] - timedelta(minutes=nxt[3])
            if now <= start or nxt[3] == 0:
                return prev[2]
            fraction = (now - start).total_seconds() / (nxt[3] * 60)
            weight = fraction * fraction * (3 - 2 * fraction)
            return prev[2] + (nxt[2] - prev[2]) * weight
    return None

def resolve_primary_step(reported, configured_c, unit):
    """Use a user-entered increment only when the device does not report one."""
    if reported is not None:
        return reported
    step = finite_number(configured_c)
    if step is None or step <= 0:
        return None
    if str(unit) == "°C":
        return step
    if str(unit) == "°F":
        return step * 1.8
    return None

def protected_target(requested, minimum, maximum, step, *, lower=None,
                     upper=None, available=True) -> Decision:
    """Quantize inside guard limits, on the original device's temperature grid."""
    if lower is None and upper is None:
        return reference_target(requested, minimum, maximum, step, available=available)
    if not available:
        return Decision(None, "device_unavailable")
    req, lo, hi, inc, floor, ceiling = map(finite_number,
        (requested, minimum, maximum, step, lower, upper))
    if any(v is None for v in (req, lo, hi, inc, floor, ceiling)) or inc <= 0 or lo > hi or floor > ceiling:
        return Decision(None, "protection_limits_unknown")
    req, lo, hi, inc, floor, ceiling = map(lambda n: Decimal(str(n)),
        (req, lo, hi, inc, floor, ceiling))
    left, right = max(lo, floor), min(hi, ceiling)
    first = ((left-lo)/inc).to_integral_value(rounding=ROUND_CEILING)
    last = ((right-lo)/inc).to_integral_value(rounding=ROUND_FLOOR)
    if first > last:
        return Decision(None, "protection_no_supported_setpoint")
    idx = ((req-lo)/inc).to_integral_value(rounding=ROUND_HALF_UP)
    result = lo + min(last, max(first, idx))*inc
    reason = "protected_floor" if req < floor else "protected_ceiling" if req > ceiling else "protected_grid" if result != req else "reference"
    return Decision(float(result), reason)

@dataclass(frozen=True)
class Monitor:
    temperature_c: float | None
    status: str
    low: bool | None = None
    high: bool | None = None

def monitor_temperature(value, age_seconds, max_age_seconds, lower, upper) -> Monitor:
    """A missing/stale measurement is not a normal temperature."""
    t, age, limit, lo, hi = map(finite_number,(value,age_seconds,max_age_seconds,lower,upper))
    if lo is None or hi is None or lo >= hi or limit is None or limit <= 0:
        return Monitor(None,"invalid_monitor_limits")
    # Use the same indoor plausibility bounds as shared-room demand.
    # An out-of-range value is unusable control evidence, not proof of a breach.
    if t is None or not -30<=t<=60 or age is None or age < 0:
        return Monitor(None,"sensor_unavailable")
    if age > limit:
        return Monitor(None,"sensor_stale")
    low, high = t < lo, t > hi
    return Monitor(t, "too_cold" if low else "too_hot" if high else "normal", low, high)
