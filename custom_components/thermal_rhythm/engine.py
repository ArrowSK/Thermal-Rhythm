"""Pure, deterministic temperature decision engine; no Home Assistant dependencies."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from math import isfinite


@dataclass(frozen=True, slots=True)
class Decision:
    """A proposed target, never an equipment command."""

    target: float | None
    reason: str


def finite_number(value: object) -> float | None:
    """Reject missing, boolean, nonnumeric and nonfinite inputs."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def reference_target(
    requested: object,
    minimum: object,
    maximum: object,
    step: object = None,
    *,
    available: bool = True,
) -> Decision:
    """Bound a reference target to reported device capabilities.

    The caller must pass all temperatures in the same unit. Quantization
    is anchored at the reported minimum; no command is ever issued.
    """
    if not available:
        return Decision(None, "device_unavailable")
    req, low, high = map(finite_number, (requested, minimum, maximum))
    if req is None or low is None or high is None or low > high:
        return Decision(None, "invalid_temperature_limits")
    target = min(high, max(low, req))
    reason = "reference" if target == req else "device_limit"
    if step is not None:
        increment = finite_number(step)
        if increment is None or increment <= 0:
            return Decision(None, "invalid_temperature_step")
        lo, hi, val, inc = map(lambda n: Decimal(str(n)), (low, high, target, increment))
        last = ((hi - lo) / inc).to_integral_value(rounding=ROUND_FLOOR)
        index = ((val - lo) / inc).to_integral_value(rounding=ROUND_HALF_UP)
        result = float(lo + min(last, max(Decimal(0), index)) * inc)
        if result != target and reason == "reference":
            reason = "device_step"
        target = result
    return Decision(target, reason)
