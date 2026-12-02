"""Dedicated helper bridge. Never calls climate, switch, or script services."""
from .engine import finite_number, reference_target
from .heating import CommandGuard, same

def helper_target(target,minimum,maximum,step):
    """Reject an unrepresentable target rather than silently undo device/protection rounding."""
    if finite_number(step) is None:
        return None
    decision=reference_target(target,minimum,maximum,step)
    return decision.target if same(decision.target,finite_number(target)) else None

class HelperBridge:
    def __init__(self,zone):
        self.zone=zone
        self.hass=zone.hass
        self.guard=CommandGuard()

    def state(self):
        entity=self.zone.options.get("compatibility_target_entity")
        if not isinstance(entity,str) or not entity.startswith("input_number."):
            return None
        return self.hass.states.get(entity)

    def target(self,decision):
        state=self.state()
        o=self.zone.options
        if state is None or not o["compatibility_verified"] or o.get("compatibility_target_entity") in [o.get(k) for k in
            ("comfort_temperature_entity","eco_temperature_entity","party_temperature_entity","window_temperature_entity","schedule_selector_entity","comfort_fallback_entity","eco_fallback_entity")]:
            return None
        if finite_number(state.state) is None:
            return None
        attrs=state.attributes
        if attrs.get("unit_of_measurement")!=self.zone.unit:
            return None
        return helper_target(decision.target,attrs.get("min"),attrs.get("max"),attrs.get("step"))

    def arm(self,decision):
        if self.target(decision) is None:
            return False
        state=self.state()
        return self.guard.arm(finite_number(state.state)) if state else False

    async def evaluate(self,decision,now,allowed):
        import asyncio
        target=self.target(decision)
        if not self.guard.armed:
            return
        if not allowed or target is None:
            self.guard.stop("compatibility_suspended")
            return
        observed=finite_number(self.state().state)
        if self.guard.ready(target,observed,now):
            try:
                async with asyncio.timeout(30):
                    await self.hass.services.async_call("input_number","set_value",
                        {"entity_id":self.zone.options["compatibility_target_entity"],"value":target},blocking=True)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.guard.stop("compatibility_command_failed")
