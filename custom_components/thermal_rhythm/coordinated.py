"""HA shared-scope adapter. No external equipment commands from Observe mode."""
from __future__ import annotations

import asyncio
import logging
from datetime import time
from time import monotonic

from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.const import UnitOfTemperature
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_CLIMATE, CONF_REFERENCE_C, DOMAIN, MODE_STANDALONE
from .coordination import Changeover, Equipment, demand, scope_devices
from .engine import finite_number
from .heating import same
from .rhythm import parse_anchor, protected_target, smooth_target

_LOGGER=logging.getLogger(__name__)

def _claims(options):
    claimed=set(scope_devices(options))
    if options.get("cooling_peer_entity"):
        claimed.add(options["cooling_peer_entity"])
    return claimed

def conflicts(hass,entry,options):
    """Block overlapping Thermal Rhythm active ownership even across loaded entries."""
    registry=getattr(hass,"config_entries",None)
    if registry is None:
        return False  # isolated pure adapter test double
    try:
        mine=_claims(options)
        for other in registry.async_entries(DOMAIN):
            if other.entry_id==entry.entry_id:
                continue
            theirs={**other.data,**other.options}
            if theirs.get("control_mode")!=MODE_STANDALONE:
                continue
            if mine & _claims(theirs):
                return True
    except (ValueError,TypeError):
        return True
    return False

class CoordinatedScope:
    def __init__(self,zone):
        self.zone=zone
        self.hass=zone.hass
        self.o=zone.options
        self.machine=Changeover()
        self.roles=scope_devices(self.o)
        self.profile_progress={}
        self.profile_pending=None
        self.profile_sent=None
        self.profile_token=None
        self.profile_status="not_applied"

    def states(self):
        result={}
        for entity in self.roles:
            state=self.hass.states.get(entity)
            if state is None:
                result[entity]=Equipment("unknown",None)
            else:
                result[entity]=Equipment(state.state,finite_number(state.attributes.get("temperature")),state.attributes.get("hvac_action"))
        return result

    def proof(self,now):
        result={}
        for role in set().union(*self.roles.values()):
            entity=self.o.get(role+"_activity_entity")
            state=self.hass.states.get(entity) if entity else None
            if state is None or state.state not in ("on","off"):
                continue
            reported=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
            if reported is None:
                continue
            age=(dt_util.utcnow()-reported).total_seconds()
            if 0<=age<=self.o["activity_max_age_minutes"]*60:
                result[role]=(state.state=="on",now-age)
        return result

    def _season(self):
        setting=self.o["season_strategy"]
        if setting=="auto":
            return self.zone.weather_preference,True,True
        if setting=="heating":
            return "winter",True,False
        if setting=="cooling":
            return "summer",False,True
        if setting=="year_round":
            return "transition",True,True
        return "unknown",False,False

    def _cool_target(self,plan):
        o=self.o
        if plan.reason in ("away","forced_eco","eco_schedule","window_open","suspected_ventilation"):
            return o["cool_eco_c"]
        if plan.reason=="forced_comfort" or not o["rhythm_enabled"]:
            return o["cool_comfort_c"]
        try:
            wake=parse_anchor(self.zone._state(o["wake_entity"])) if o.get("wake_entity") else None
            bed=parse_anchor(self.zone._state(o["bed_entity"])) if o.get("bed_entity") else None
            return smooth_target(dt_util.now(),o["cool_comfort_c"],o["cool_sleep_c"],
                time.fromisoformat(o["wake_time"]),time.fromisoformat(o["bed_time"]),
                o["rise_minutes"],o["fall_minutes"],wake,bed,cooling=True)
        except (ValueError,TypeError,OverflowError):
            return None

    def _target(self,entity,requested,lower,upper):
        state=self.hass.states.get(entity)
        attrs=state.attributes if state else {}
        unit=self.zone.unit
        cv=lambda value: TemperatureConverter.convert(value,UnitOfTemperature.CELSIUS,unit)
        return protected_target(cv(requested) if requested is not None else None,
            attrs.get("min_temp"),attrs.get("max_temp"),attrs.get("target_temp_step"),
            lower=cv(lower),upper=cv(upper),available=state is not None and state.state not in ("unknown","unavailable"))

    def calculate(self,plan,monitor):
        o=self.o
        season,allow_heat,allow_cool=self._season()
        roles=set().union(*self.roles.values())
        heat_enabled="heat" in roles and allow_heat
        cool_enabled="cool" in roles and allow_cool
        lower=o["protected_min_c"] if o["pet_guard"] else 5
        upper=o["protected_max_c"] if o["pet_guard"] else 40
        h=plan.target_c
        c=self._cool_target(plan) if plan.permits_write else None
        heat_targets={}
        cool_targets={}
        # Round inside protection bounds first, then check actual equipment grid separation.
        for entity,rs in self.roles.items():
            if "heat" in rs and h is not None:
                heat_targets[entity]=self._target(entity,h,lower,upper).target
            if "cool" in rs and c is not None:
                cool_targets[entity]=self._target(entity,c,lower,upper).target
        def celsius(value):
            return TemperatureConverter.convert(value,self.zone.unit,UnitOfTemperature.CELSIUS)
        heat=max(map(celsius,heat_targets.values())) if heat_targets and None not in heat_targets.values() else None
        cool=min(map(celsius,cool_targets.values())) if cool_targets and None not in cool_targets.values() else None
        valid=(plan.permits_write and monitor.temperature_c is not None and season!="unknown"
               and (not heat_enabled or heat is not None) and (not cool_enabled or cool is not None)
               and (not (heat_enabled and cool_enabled) or cool-heat>=o["hvac_deadband_c"]-1e-8))
        from .environment import HVACAdvice
        advice=demand(monitor.temperature_c,heat,cool,season,self.machine.desired_role,
            deadband=o["hvac_deadband_c"],tolerance=o["demand_tolerance_c"],
            margin=o["opposite_season_margin_c"],lower=lower if o["pet_guard"] else None,
            upper=upper if o["pet_guard"] else None,
            ventilating=plan.reason in ("window_open","suspected_ventilation"),
            heat_enabled=heat_enabled,cool_enabled=cool_enabled) if valid else HVACAdvice("idle","invalid_scope_inputs")
        return advice,heat_targets,cool_targets,valid

    def eligible(self):
        if conflicts(self.hass,self.zone.entry,self.o):
            return False
        roles=set().union(*self.roles.values())
        if roles=={"heat","cool"} and self.o.get("heat_activity_entity")==self.o.get("cool_activity_entity"):
            return False
        if self.o.get("cooling_peer_entity") and "cool" not in self.roles.get(self.o["cooling_peer_entity"],()):
            return False
        if self.o.get("profile_script") and (not self.o["profile_script_verified"] or not self.o.get("profile_device")):
            return False
        if any("heat" in rs for rs in self.roles.values()) and not self.o["space_heating_off_safe"]:
            return False
        for entity,rs in self.roles.items():
            state=self.hass.states.get(entity)
            attrs=state.attributes if state else {}
            if not {"off",*rs}.issubset(set(attrs.get("hvac_modes") or [])):
                return False
            try:
                if not int(attrs.get("supported_features",0)) & ClimateEntityFeature.TARGET_TEMPERATURE:
                    return False
            except (TypeError,ValueError):
                return False
        return True

    def arm(self,plan,monitor):
        now=monotonic()
        _,_,_,valid=self.calculate(plan,monitor)
        if not valid or not self.eligible() or set(self.proof(now))!=set().union(*self.roles.values()):
            return False
        states=self.states()
        active={s.mode for s in states.values() if s.mode!="off"}
        if any(s.mode=="off" and s.action in ("heating","cooling") for s in states.values()):
            return False
        if any(value[0] for role,value in self.proof(now).items() if role not in active):
            return False
        result=self.machine.arm(states,self.roles,now)
        if result:
            self.profile_progress.clear()
            self.profile_pending=None
            self.profile_token=None
        return result

    async def _call(self,domain,service,data):
        try:
            async with asyncio.timeout(30):
                await self.hass.services.async_call(domain,service,data,blocking=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.machine.stop("command_failed")
            _LOGGER.exception("Thermal Rhythm coordinated command failed")

    async def _profile(self,advice,targets,now):
        """Capability-checked native settings and explicitly verified discrete script."""
        o=self.o
        entity=o.get("profile_device")
        if not entity or advice.mode!="cool" or entity not in targets:
            self.profile_token=None
            self.profile_progress.clear()
            self.profile_pending=None
            return
        state=self.hass.states.get(entity)
        if state is None or state.state!="cool":
            return
        token=(entity,targets[entity])
        if self.profile_token!=token:
            first=self.profile_token is None
            self.profile_token=token
            self.profile_progress={ "script": not first and not o["profile_reapply_script"] }
        if self.profile_pending:
            attr,value=self.profile_pending
            if state.attributes.get(attr)==value:
                self.profile_progress[attr]=True
                self.profile_pending=None
            elif now-self.profile_sent>=90:
                self.machine.stop("profile_ack_timeout")
                self.profile_status="profile_ack_timeout"
                return
            else:
                return
        if not same(finite_number(state.attributes.get("temperature")),targets[entity]):
            return
        for attr,key,choices,feature,service in (
            ("fan_mode","profile_fan","fan_modes",ClimateEntityFeature.FAN_MODE,"set_fan_mode"),
            ("swing_mode","profile_swing","swing_modes",ClimateEntityFeature.SWING_MODE,"set_swing_mode"),
            ("preset_mode","profile_preset","preset_modes",ClimateEntityFeature.PRESET_MODE,"set_preset_mode")):
            value=o[key]
            if not value or self.profile_progress.get(attr):
                continue
            if not int(state.attributes.get("supported_features",0)) & feature or value not in (state.attributes.get(choices) or []):
                self.machine.stop("unsupported_device_profile")
                self.profile_status="unsupported_"+attr
                return
            if state.attributes.get(attr)==value:
                self.profile_progress[attr]=True
                continue
            self.profile_pending=(attr,value)
            self.profile_sent=now
            self.profile_status="applying_"+attr
            await self._call("climate",service,{"entity_id":entity,attr:value})
            return
        script=o.get("profile_script")
        if script and not self.profile_progress.get("script"):
            if not o["profile_script_verified"] or not script.startswith("script."):
                self.machine.stop("unverified_profile_script")
                return
            self.profile_progress["script"]=True  # never retry an uncertain IR action
            self.profile_status="script_sent_unverified"
            await self._call("script",script.split(".",1)[1],{})
            return
        self.profile_status="applied" if not script else "script_sent_unverified"

    async def evaluate(self,plan,monitor):
        advice,heat,cool,valid=self.calculate(plan,monitor)
        now=monotonic()
        selected=self.hass.states.get(self.o["profile_device"]) if self.o.get("profile_device") else None
        if selected is None or selected.state!="cool":
            self.profile_token=None
            self.profile_pending=None
            self.profile_progress.clear()
        targets=heat if advice.mode=="heat" else cool if advice.mode=="cool" else {}
        if self.machine.armed:
            if self.o["control_mode"]!=MODE_STANDALONE or not valid or not self.eligible():
                self.machine.stop("scope_suspended")
            else:
                # A profile command may still be awaiting acknowledgement. Do not start
                # another profile or actuator operation until it resolves or disarms.
                if self.profile_pending and advice.mode=="cool":
                    states=self.states()
                    if self.machine._inspect(states,self.roles,now):
                        proof=self.proof(now)
                        active={s.mode for s in states.values() if s.mode!="off"}
                        if set(proof)!=set().union(*self.roles.values()) or any(v[0] for r,v in proof.items() if r not in active):
                            self.machine.stop("activity_confirmation_unavailable_or_conflicting")
                        else:
                            await self._profile(advice,targets,now)
                else:
                    if advice.mode!="cool":
                        self.profile_pending=None
                        if not any(s.mode=="cool" for s in self.states().values()):
                            self.profile_token=None
                            self.profile_progress.clear()
                    command=self.machine.step(self.states(),self.roles,self.proof(now),advice.mode,targets,now,
                        dwell=self.o["changeover_minutes"]*60,compressor=self.o["compressor_off_minutes"]*60,
                        min_run=self.o["compressor_run_minutes"]*60,
                        urgent=advice.reason in ("protected_low","protected_high"),
                        shutdown_timeout=self.o["shutdown_timeout_minutes"]*60)
                    if command:
                        if command.mode=="off":
                            await self._call("climate","set_hvac_mode",{"entity_id":command.entity,"hvac_mode":"off"})
                        else:
                            data={"entity_id":command.entity,"temperature":command.target}
                            if self.states()[command.entity].mode!=command.mode:
                                data["hvac_mode"]=command.mode
                            await self._call("climate","set_temperature",data)
                    elif self.machine.armed and self.machine.status=="maintaining_cool":
                        await self._profile(advice,targets,now)
        return {"requested_hvac_mode":advice.mode,"hvac_decision_reason":advice.reason,
            "heating_targets":heat,"cooling_targets":cool,"scope_valid":valid,
            "profile_status":self.profile_status,"equipment_mode":self.o["equipment_mode"],
            "scope_equipment":list(self.roles),"control_status":self.machine.status,
            "armed":self.machine.armed}
