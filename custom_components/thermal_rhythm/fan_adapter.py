"""Optional circulation-only fan entities, separately armed from HVAC."""
import asyncio
from homeassistant.util import dt as dt_util
from datetime import time
from .circulation import FanSession,request_fan
from .heating import in_period
from .coordinated import conflicts

class Circulation:
    def __init__(self,zone):
        self.z=zone
        self.o=zone.options
        self.armed=False
        self.sessions={e:FanSession() for e in self.o["fan_entities"]}
        self.reason="disabled"

    def arm(self):
        if (not self.z.dispatch_permitted or self.armed or self.o["control_mode"]=="observe" or not self.o["fan_verified"]
                or self.o["fan_mode"]=="off" or not self.sessions
                or conflicts(self.z.hass,self.z.entry,self.o)
                or self.z.closed or not self.z.options.get("room_temperature_entity")
                or not (self.o["presence_entities"] or self.o["room_presence_entities"])
                or (self.o["fan_mode"]=="balance" and not self.o.get("fan_secondary_sensor"))):
            return False
        if self.z.options.get("migration_review") and not self.o["migration_review_confirmed"]:
            return False
        from .dependency_audit import live_dependencies
        if live_dependencies(self.z.hass,set(self.sessions))["references"] and not self.o["dependency_review_confirmed"]:
            return False
        for e,s in self.sessions.items():
            state=self.z.hass.states.get(e)
            if not e.startswith("fan.") or state is None or state.state!="off" or s.pending or s.owned:
                return False
        for s in self.sessions.values():
            s.reset()
        self.armed=True
        return True

    def stop(self):
        # Disarm schedules a normal off request for owned fans, not manually started ones.
        self.armed=False

    async def evaluate(self,plan,monitor,now):
        o=self.o
        if not self.sessions:
            return {"fan_armed":False,"fan_reason":"disabled","fan_status":{}}
        secondary,_=self.z._temperature_report(o.get("fan_secondary_sensor"),o["sensor_max_age_minutes"]*60)
        gradient=abs(secondary-monitor.temperature_c) if secondary is not None and monitor.temperature_c is not None else None
        local=dt_util.now().time()
        try:
            quiet=o["fan_quiet_enabled"] and in_period(local,time.fromisoformat(o["fan_quiet_start"]),time.fromisoformat(o["fan_quiet_end"]))
        except (ValueError,TypeError):
            quiet=True
        occupied=self.z.inputs.room_home if o["room_presence_entities"] else self.z.inputs.household_home if o["presence_entities"] else None
        if o["presence_entities"]:
            actual=[self.z._state(e) for e in o["presence_entities"]]
            # Proximity anticipation is not actual occupancy.
            present=True if "home" in actual else None if any(v in ("unknown","unavailable","") for v in actual) else False
            if present is not True:
                occupied=present
        source=self.z.hass.states.get(self.z.source)
        activity=source.attributes.get("hvac_action") if source else None
        if self.z.coordinator:
            proof=self.z.coordinator.proof(now)
            expected=set().union(*self.z.coordinator.roles.values())
            active=any(v[0] for v in proof.values()) if set(proof)==expected else None
        else:
            active=activity in ("heating","cooling") if activity in ("heating","cooling","idle","off") else None
        # A seasonal heating disable must not disable independent summer fan comfort.
        closed=all(self.z._state(e)=="off" for e in o["window_entities"]) and not self.z.ventilation.suspected
        safe=(plan.permits_write or plan.reason=="season_disabled" and closed) and monitor.status=="normal" and self.z.health.power_ready and plan.reason not in ("window_open","suspected_ventilation")
        permitted=o["control_mode"]!="observe" and o["fan_verified"] and not conflicts(self.z.hass,self.z.entry,o)
        if o.get("migration_review") and not o["migration_review_confirmed"]:
            permitted=False
        if not permitted or not self.z.dispatch_permitted:
            self.armed=False
        wants=[]
        for entity,session in self.sessions.items():
            want,reason=request_fan(o["fan_mode"],occupied=occupied,allow_empty=o["fan_allow_empty"],
                quiet=quiet,safe=safe,indoor=monitor.temperature_c,comfort=o["fan_comfort_c"],
                gradient=gradient,threshold=o["fan_gradient_c"],hysteresis=o["fan_hysteresis_c"],
                running=session.owned,hvac_active=active)
            wants.append(want)
            self.reason=reason
            state=self.z.hass.states.get(entity)
            if not permitted or (not self.armed and not session.owned and session.pending is None):
                continue
            command=session.step(state.state if state else None,want,now,o["fan_max_minutes"]*60,self.armed)
            if command and not conflicts(self.z.hass,self.z.entry,self.o) and (command=="off" or self.z.dispatch_permitted):
                try:
                    async with asyncio.timeout(30):
                        await self.z.hass.services.async_call("fan","turn_"+command,{"entity_id":entity},blocking=True)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    session.blocked=True
                    session.status="command_failed"
        return {"fan_armed":self.armed,"fan_reason":self.reason,"fan_requested":any(wants),
                "fan_gradient_c":gradient,"fan_status":{e:s.status for e,s in self.sessions.items()}}
