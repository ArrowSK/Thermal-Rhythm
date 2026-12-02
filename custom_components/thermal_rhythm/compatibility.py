"""Guarded external-controller bridge; native mode only writes verified virtual climates."""
import asyncio
from .engine import finite_number, reference_target
from .heating import CommandGuard, same

NATIVE_PLATFORMS={"better_thermostat":"better_thermostat","versatile_thermostat":"versatile_thermostat"}

def helper_target(target,minimum,maximum,step):
    """Reject an unrepresentable target rather than silently undo device/protection rounding."""
    if finite_number(step) is None:
        return None
    decision=reference_target(target,minimum,maximum,step)
    return decision.target if same(decision.target,finite_number(target)) else None

def registered_platform(hass,entity):
    try:
        from homeassistant.helpers import entity_registry as er
        entry=er.async_get(hass).async_get(entity)
        return entry.platform if entry else None
    except (AttributeError,TypeError,KeyError):
        return None

class HelperBridge:
    def __init__(self,zone):
        self.zone=zone
        self.hass=zone.hass
        self.guard=CommandGuard()

    @property
    def native(self):
        return self.zone.options["compatibility_transport"]=="native_climate"

    def state(self):
        o=self.zone.options
        if self.native:
            expected=NATIVE_PLATFORMS.get(o["compatibility_controller"])
            underlying=o["compatibility_underlying_entities"]
            source=self.zone.source
            if (not expected or registered_platform(self.hass,source)!=expected or not underlying
                    or source in underlying or len(underlying)!=len(set(underlying))
                    or any(not isinstance(e,str) or not e.startswith("climate.") for e in underlying)):
                return None
            if any(self.hass.states.get(e) is None or self.hass.states.get(e).state in ("unknown","unavailable") for e in underlying):
                return None
            state=self.hass.states.get(source)
            return state if self.zone._eligible(state) else None
        entity=o.get("compatibility_target_entity")
        if not isinstance(entity,str) or not entity.startswith("input_number."):
            return None
        if o["compatibility_controller"]=="ahc":
            controller=o.get("compatibility_automation_entity") or ""
            state=self.hass.states.get(controller)
            if not controller.startswith("automation.") or state is None or state.state!="on":
                return None
        return self.hass.states.get(entity)

    def observed(self,state):
        return finite_number(state.attributes.get("temperature") if self.native else state.state) if state else None

    def target(self,decision):
        state=self.state()
        o=self.zone.options
        if state is None or not o["compatibility_verified"]:
            return None
        if self.native:
            return decision.target if self.observed(state) is not None else None
        if o.get("compatibility_target_entity") in [o.get(k) for k in
            ("comfort_temperature_entity","eco_temperature_entity","party_temperature_entity","window_temperature_entity","schedule_selector_entity","comfort_fallback_entity","eco_fallback_entity")]:
            return None
        if self.observed(state) is None:
            return None
        attrs=state.attributes
        if attrs.get("unit_of_measurement")!=self.zone.unit:
            return None
        return helper_target(decision.target,attrs.get("min"),attrs.get("max"),attrs.get("step"))

    def arm(self,decision):
        if self.guard.armed or self.target(decision) is None:
            return False
        return self.guard.arm(self.observed(self.state()))

    async def evaluate(self,decision,now,allowed):
        target=self.target(decision)
        if not self.guard.armed:
            return
        if not self.zone.dispatch_permitted or not allowed or target is None:
            self.guard.stop("compatibility_suspended")
            return
        observed=self.observed(self.state())
        if self.guard.ready(target,observed,now):
            try:
                async with asyncio.timeout(30):
                    if self.native:
                        await self.hass.services.async_call("climate","set_temperature",
                            {"entity_id":self.zone.source,"temperature":target},blocking=True)
                    else:
                        await self.hass.services.async_call("input_number","set_value",
                            {"entity_id":self.zone.options["compatibility_target_entity"],"value":target},blocking=True)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.guard.stop("compatibility_command_failed")
