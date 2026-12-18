"""HA adapter: observe by default; explicitly armed, heat-setpoint-only control."""
from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import time, timedelta
from time import monotonic
import logging

from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.const import UnitOfTemperature
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_CLIMATE, CONF_REFERENCE_C, DEFAULTS, MODE_STANDALONE, OPTIONAL_ENTITIES
from .engine import finite_number
from .boiler import BoilerTrim, HeatingPeriods, COMFORT, setup_error as boiler_error
from .coordinated import CoordinatedScope, conflicts
from .health import EquipmentHealth
from .master import enabled as master_enabled
from .incident_adapter import IncidentAdapter
from .incidents import startup_reporting
from .manual_adapter import ManualControl
from .fan_adapter import Circulation
from .trv_adapter import TRVAdapter
from .trv import compensated_target
from .dependency_audit import live_dependencies
from .coordinated import _claims
from .compatibility import HelperBridge
from .policy_inputs import PolicyInputs
from .advanced import bounded_adjustment, adjusted_temperatures
from .environment import Ventilation, VentilationDetector, OutdoorSeason, heating_peer_clear
from .heating import CommandGuard, Policy, in_period, policy, same
from .rhythm import Monitor, monitor_temperature, parse_anchor, protected_target, resolve_primary_step, smooth_target

_LOGGER = logging.getLogger(__name__)

class ZoneController:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.loaded_configuration = (deepcopy(dict(entry.data)), deepcopy(dict(entry.options)))
        self.options = {**DEFAULTS, **entry.data, **entry.options}
        if "eco_temperature_c" not in entry.options:
            self.options["eco_temperature_c"] = min(self.options[CONF_REFERENCE_C], self.options["eco_temperature_c"])
        if "sleep_temperature_c" not in entry.options:
            self.options["sleep_temperature_c"] = min(self.options[CONF_REFERENCE_C], self.options["sleep_temperature_c"])
        self.source = self.options[CONF_CLIMATE]
        self.guard = CommandGuard()
        self.boiler = BoilerTrim()
        self.heating_periods = HeatingPeriods()
        self.boiler_info = {}
        self.listeners = []
        self.unsub = []
        self.closed = False
        self.loaded_at = monotonic()
        self.initial_recovery = False
        self.task = None
        self.dirty = False
        self.lock = asyncio.Lock()
        self.value = None
        self.attrs = {}
        self.last_arm_failure=None
        self.unit = hass.config.units.temperature_unit
        self.monitor = Monitor(None, "not_configured")
        self.monitor_source = None
        self.monitor_report = None
        self._evaluated_monitor_source = None
        self.ventilation_detector = VentilationDetector()
        self.ventilation = Ventilation(False, "disabled")
        self.outdoor_season = OutdoorSeason()
        self.outdoor_c = None
        self.weather_preference = "unknown"
        self.inputs = PolicyInputs(self)
        self.trv = TRVAdapter(self)
        self.dependency_report={"references":[],"complete":False}
        self.last_audit=None
        self.bridge = HelperBridge(self) if self.options["control_mode"]=="compatibility" else None
        self.health = EquipmentHealth(self)
        self.circulation = Circulation(self)
        self.coordinator = CoordinatedScope(self) if self.options["equipment_mode"] != "heating" or self.health.backups or self.options["shared_heat_room_entities"] or self.options["heating_demand_control"] else None
        self.manual = ManualControl(self)
        self.incidents = IncidentAdapter(self)
        from .emergency_ir import EmergencyIR
        self.emergency = EmergencyIR(self)
        from .restart import RestartRestore
        self.restart = RestartRestore(self)

    @callback
    def start(self):
        entities = {self.source, *self.options["presence_entities"], *self.options["window_entities"]}
        entities.update(self.options[k] for k in OPTIONAL_ENTITIES if self.options.get(k))
        for key in ("schedule_entities","room_presence_entities","party_entities","force_eco_entities","compatibility_underlying_entities","fan_entities"):
            entities.update(self.options[key])
        entities.update(self.options["shared_heat_room_entities"])
        if self.coordinator:
            entities.update(self.coordinator.primary_roles)
            entities.update(self.coordinator.backup_roles)
        self.unsub = [
            async_track_state_change_event(self.hass, list(entities), self.request),
            async_track_time_interval(self.hass, self.request, timedelta(seconds=30)),
        ]
        self.request()

    @callback
    def stop(self):
        self.closed = True
        self.incidents.stop()
        self.circulation.stop()
        self.guard.stop("unloaded")
        self.emergency.stop("unloaded")
        self.trv.stop()
        if self.bridge:
            self.bridge.guard.stop("unloaded")
        if self.coordinator:
            self.coordinator.machine.stop("unloaded")
        for unsub in self.unsub:
            unsub()
        if self.task and not self.task.done():
            self.task.cancel()

    @callback
    def subscribe(self, listener):
        self.listeners.append(listener)
        return lambda: self.listeners.remove(listener)

    @callback
    def request(self, *_):
        if self.closed or self.restart.stopping:
            return
        # Do not lose brief unavailable transitions when evaluations coalesce.
        if _ and self.coordinator and self.options.get("allow_heat_resume_after_ac_off"):
            data=getattr(_[0],"data",{})
            if data.get("entity_id") in self.coordinator.cooling_roles:
                state=data.get("new_state")
                if (state is None or state.state in ("unknown","unavailable") or state.attributes.get("restored")
                        or state.attributes.get("assumed_state") is not True):
                    self.restart.ac_feedback_losses+=1
                elif self.restart.ac_wait is not None and (state.state!="off" or self.coordinator.cooling_conflict()):
                    self.restart.ac_wait["off_since"]=None
        self.dirty = True
        if self.task is None or self.task.done():
            self.task = self.hass.async_create_task(self._run())

    def _state(self, entity_id, default="unknown"):
        if not entity_id:
            return default
        state = self.hass.states.get(entity_id)
        return state.state if state else "unknown"

    def _eligible(self, state):
        if state is None or state.state != "heat":
            return False
        attrs = state.attributes
        try:
            supported = int(attrs.get("supported_features", 0))
        except (ValueError, TypeError):
            return False
        return bool(supported & ClimateEntityFeature.TARGET_TEMPERATURE) and finite_number(attrs.get("temperature")) is not None

    def _policy(self, *, apply_rhythm=True):
        o = self.options
        heat_policy=self.coordinator is None or (o["equipment_mode"]=="heating" and (o["heating_demand_control"] or o["shared_heat_room_entities"]))
        # Combined scopes may apply the heating away target while keeping
        # cooling on its independently calculated Eco target.
        away_heat_policy=heat_policy or o["equipment_mode"] in ("combined","reversible")
        if o["schedule_entities"]:
            scheduled=self.inputs.schedule()
        elif o.get("schedule_entity"):
            s = self._state(o["schedule_entity"])
            scheduled = {"on": True, "off": False}.get(s)
        elif o["daily_schedule"] and not o["rhythm_enabled"]:
            try:
                scheduled = in_period(dt_util.now().time(), time.fromisoformat(o["comfort_start"]), time.fromisoformat(o["comfort_end"]))
            except (TypeError, ValueError):
                scheduled = None
        else:
            scheduled = True
        windows = tuple(self._state(x) for x in o["window_entities"])
        inferred = self.ventilation.suspected and not any(w == "on" for w in windows)
        if inferred:
            windows += ("on",)
        now=monotonic()
        home,windows,party,force_eco=self.inputs.evaluate(now,windows)
        # Frost protection is independent of presence and the daily schedule,
        # but never bypasses the master pause or equipment dispatch guards.
        if o["frost_always_enabled"] and self.custom_condition_clear and self.explicit_hold_clear:
            frost_monitor=self._monitor()
            if frost_monitor.temperature_c is not None and frost_monitor.temperature_c<o["frost_temperature_c"]:
                if o["equipment_mode"]=="cooling":
                    return Policy(None,"frost_heating_unavailable",False)
                return Policy(o["frost_temperature_c"],"frost_protection",True)
        # Explicit cross-season authorization makes a verified room breach
        # independent of comfort inputs. Never bypass a manual pause, an
        # unknown window/legacy gate, or an explicitly suspended season.
        if (o["pet_guard"] and o["pet_guard_cross_season"] and self.coordinator
                and o["season_strategy"]!="suspended" and self.custom_condition_clear
                and self.explicit_hold_clear
                and all(self._state(entity) in ("on","off") for entity in o["window_entities"])
                and (o["season_gate_mode"]!="legacy" or self._state(o.get("season_entity"),"on") in ("on","off"))):
            protected=self._monitor().temperature_c
            if protected is not None and protected<o["protected_min_c"]:
                return Policy(o["protected_min_c"],"pet_protection_low",True)
            if protected is not None and protected>o["protected_max_c"]:
                return Policy(o["protected_max_c"],"pet_protection_high",True)
        comfort,eco=self.inputs.comfort_eco()
        input_comfort,input_eco=comfort,eco
        if o["rhythm_enabled"] and o["continuous_curve"] and o["curve_points"]:
            from .advanced import smooth_weekly_temperatures
            comfort,eco=smooth_weekly_temperatures(dt_util.now(),comfort,eco,o["weekly_adjustments"])
        else:
            comfort,eco=adjusted_temperatures(dt_util.now(),comfort,eco,o["weekly_adjustments"])
        self.input_issues=[]
        for value,label,key,fallback in (
            (input_comfort,"Comfort temperature","comfort_temperature_entity","comfort_fallback_entity"),
            (input_eco,"Eco temperature","eco_temperature_entity","eco_fallback_entity"),
        ):
            if value is None:
                entities=[o.get(key)]
                if o.get("dynamic_fallback"):
                    entities.append(o.get(fallback))
                self.input_issues.append({"input":label,"entities":[entity for entity in entities if entity]})
        if (comfort is None or eco is None) and not self.input_issues:
            self.input_issues.append({"input":"Comfort and Eco temperatures or weekly adjustments are inconsistent","entities":[]})
        for value,label,key in ((party,"Comfort override","party_entities"),(force_eco,"Eco override","force_eco_entities")):
            if value is None:
                self.input_issues.append({"input":label,"entities":[entity for entity in o[key] if self.inputs.boolean(entity) is None]})
        if not self.custom_condition_clear:
            return Policy(None,"custom_condition_blocked",False)
        if comfort is None or eco is None or party is None or force_eco is None:
            return Policy(None,"advanced_input_unknown",False)
        if o["season_strategy"]=="suspended" or (self.coordinator is None and o["season_strategy"]=="cooling"):
            return Policy(None,"season_disabled",False)
        season=self._state(o.get("season_entity"),"on") if o["season_gate_mode"]=="legacy" else "on"
        if o["season_gate_mode"]=="legacy" and o["season_invert"] and o.get("season_entity"):
            season={"on":"off","off":"on"}.get(season,"unknown")
        profile="eco" if force_eco else "comfort" if party else o["profile"]
        plan=policy(comfort,eco,scheduled=scheduled,presence=("home" if home is True else "not_home" if home is False else "unknown",),
            windows=windows,season=season,hold=self._state(o.get("hold_entity"),"off"),profile=profile)
        if party and not force_eco and plan.reason=="forced_comfort":
            target=self.inputs.temperature("party_temperature_entity",o["party_temperature_c"])
            if target is None or not 5<=target<=40:
                return Policy(None,"party_temperature_unknown",False)
            plan=Policy(target,"party",True)
        if plan.reason=="window_open" and (self.coordinator is None or o["window_open_action"]=="setback"):
            target=self.inputs.temperature("window_temperature_entity",o["window_setback_c"] or eco)
            if target is None or not 5<=target<=40:
                return Policy(None,"window_temperature_unknown",False)
            plan=Policy(target,"window_open",True)
        if plan.reason=="away" and o["away_offset_c"]>0 and away_heat_policy:
            schedule_away=o["away_schedule_offset"] and scheduled is True and self.inputs.household_home is False
            room_away=o["away_room_offset"] and self.inputs.room_home is False and self.inputs.room_gate is True and (self.inputs.household_home is True or o["away_room_ignore_people"] and self.inputs.household_home is False)
            if schedule_away or room_away:
                plan=Policy(max(5,comfort-o["away_offset_c"]),"away",True)
        if heat_policy and o.get("force_max_entity") and self.inputs.boolean(o["force_max_entity"]) is True and plan.reason in ("comfort_schedule","adaptive_rhythm","forced_comfort"):
            # Force maximum remains a temperature request, not a valve override.
            state=self.hass.states.get(self.source)
            maximum=finite_number(state.attributes.get("max_temp")) if state else None
            if maximum is not None:
                maximum=TemperatureConverter.convert(maximum,self.unit,UnitOfTemperature.CELSIUS)
                plan=Policy(min(o["force_max_temperature_c"],maximum),"force_max",True)
        if plan.reason=="away" and away_heat_policy and o["frost_after_hours"]>0 and self.inputs.absent_since is not None and now-self.inputs.absent_since>=o["frost_after_hours"]*3600:
            plan=Policy(o["frost_temperature_c"],"frost_after_absence",True)
        if inferred and plan.reason == "window_open":
            plan = Policy(plan.target_c, "suspected_ventilation", plan.permits_write)
        if apply_rhythm and o["rhythm_enabled"] and plan.reason == "comfort_schedule":
            try:
                wake = parse_anchor(self._state(o["wake_entity"])) if o.get("wake_entity") else None
                bed = parse_anchor(self._state(o["bed_entity"])) if o.get("bed_entity") else None
                target = smooth_target(dt_util.now(), comfort, o["sleep_temperature_c"],
                    time.fromisoformat(o["wake_time"]), time.fromisoformat(o["bed_time"]),
                    o["rise_minutes"], o["fall_minutes"], wake, bed, extra_points=o["curve_points"], continuous_curve=o["continuous_curve"])
            except (TypeError, ValueError, OverflowError):
                target = None
            if target is None:
                return Policy(None, "rhythm_invalid", False)
            plan=Policy(target, "adaptive_rhythm", True)
        if self.coordinator is None and o["responsive_offset_c"]>0 and plan.reason in ("comfort_schedule","adaptive_rhythm","party","forced_comfort"):
            actual=self._monitor().temperature_c
            target=bounded_adjustment(plan.target_c,actual,o["responsive_offset_c"],o["responsive_threshold_c"])
            if target is None:
                return Policy(None,"responsive_sensor_unknown",False)
            plan=Policy(target,plan.reason,True)
        if self.coordinator is None and o["calibration_mode"]=="generic" and self.inputs.calibration_allowed() and plan.reason in ("comfort_schedule","adaptive_rhythm","forced_comfort","party"):
            state=self.hass.states.get(self.source)
            raw=finite_number(state.attributes.get("current_temperature")) if state else None
            reported=TemperatureConverter.convert(raw,self.unit,UnitOfTemperature.CELSIUS) if raw is not None else None
            target=compensated_target(plan.target_c,self._monitor().temperature_c,reported,o["calibration_limit_c"])
            if target is None:
                return Policy(None,"calibration_input_unknown",False)
            plan=Policy(target,plan.reason,True)
        return plan

    def _temperature_report(self, entity, max_age):
        state = self.hass.states.get(entity) if entity else None
        if state is None or state.attributes.get("device_class") != "temperature":
            return None, None
        value = finite_number(state.state)
        unit = state.attributes.get("unit_of_measurement")
        if value is None or unit not in (UnitOfTemperature.CELSIUS, UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.KELVIN):
            return None,None
        reported = getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
        if reported is None:
            return None,None
        age = (dt_util.utcnow()-reported).total_seconds()
        if not 0 <= age <= max_age:
            return None,None
        return TemperatureConverter.convert(value,unit,UnitOfTemperature.CELSIUS), reported.timestamp()

    def _peer_clear(self):
        peer = self.options.get("cooling_peer_entity")
        if not peer:
            return True
        state = self.hass.states.get(peer)
        return state is not None and heating_peer_clear(state.state,state.attributes.get("hvac_action"))

    def _environment(self, state):
        o = self.options
        now = dt_util.utcnow().timestamp()
        self.outdoor_c, _ = self._temperature_report(o.get("outdoor_temperature_entity"),o["outdoor_max_age_minutes"]*60)
        # Reject common failed-sensor sentinels before seasonal inference.
        if self.outdoor_c is not None and not -90<=self.outdoor_c<=65:
            self.outdoor_c=None
        self.weather_preference = self.outdoor_season.update(monotonic(),self.outdoor_c, heat_below=o["heat_below_c"],cool_above=o["cool_above_c"])
        if not o["thermal_window_detection"]:
            return
        indoor, report = self._temperature_report(self.monitor_source,o["window_period_minutes"]*60)
        cooling_possible = (state is None or state.state not in ("heat","off")
            or state.attributes.get("hvac_action") == "cooling" or not self._peer_clear())
        if self.coordinator:
            cooling_possible = self.coordinator.heat_only or any(s.mode not in ("heat","off") or s.action=="cooling" for s in self.coordinator.states().values())
            if "cool" in set().union(*self.coordinator.roles.values()):
                proof = self.coordinator.proof(monotonic()).get("cool")
                cooling_possible = cooling_possible or proof is None or proof[0]
        self.ventilation = self.ventilation_detector.update(now,report,indoor,self.outdoor_c,
            cooling_possible=cooling_possible,drop_c=o["window_drop_c"],
            window_seconds=o["window_period_minutes"]*60,gap_c=o["window_outdoor_gap_c"],
            max_seconds=o["window_max_minutes"]*60)

    def _monitor(self):
        o = self.options
        primary = o.get("room_temperature_entity")
        self.monitor_source = self.monitor_report = None
        if not primary:
            return Monitor(None, "sensor_unavailable" if o["pet_guard"] or o["frost_always_enabled"] else "not_configured")
        def read(entity):
            state=self.hass.states.get(entity) if entity else None
            if (state is None or state.attributes.get("device_class")!="temperature"
                    or state.attributes.get("restored") is True):
                return Monitor(None,"sensor_unavailable"),None
            raw=finite_number(state.state)
            unit=state.attributes.get("unit_of_measurement")
            if raw is None or unit not in (UnitOfTemperature.CELSIUS,UnitOfTemperature.FAHRENHEIT,UnitOfTemperature.KELVIN):
                return Monitor(None,"sensor_unavailable"),None
            reported=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
            age=(dt_util.utcnow()-reported).total_seconds() if reported else None
            monitor=monitor_temperature(TemperatureConverter.convert(raw,unit,UnitOfTemperature.CELSIUS),age,
                o["sensor_max_age_minutes"]*60,o["protected_min_c"],o["protected_max_c"])
            return monitor,reported.timestamp() if reported and monitor.temperature_c is not None else None
        result,report=read(primary)
        selected=primary
        if result.status in ("sensor_unavailable","sensor_stale") and o.get("room_temperature_fallback_entity"):
            selected=o["room_temperature_fallback_entity"]
            fallback,fallback_report=read(selected)
            if fallback.temperature_c is not None:
                result,report=fallback,fallback_report
            else:
                selected=None
        if result.temperature_c is not None:
            self.monitor_source,self.monitor_report=selected,report
        return result

    def _monitor_allows_write(self, monitor):
        return (not self.options["pet_guard"] and not self.options["frost_always_enabled"]
                and not self.options.get("room_temperature_entity")
                or monitor.status in ("normal", "too_cold", "too_hot"))

    def _refresh_monitor(self):
        self.monitor=self._monitor()
        # Other safety checks also read _monitor(); compare against the last
        # evaluated source, not a transient read during command preparation.
        previous_source=self._evaluated_monitor_source
        self._evaluated_monitor_source=self.monitor_source
        if previous_source!=self.monitor_source:
            self.ventilation_detector=VentilationDetector()
            self.health.tracker.trend.clear()

    def boiler_target(self, plan, now, base, *, allowed=True):
        """Return a Celsius request for the ordinary, already permitted heating path."""
        trim = self.boiler
        if not self.options.get("modulating_boiler"):
            return base
        self.boiler_info = {"status": "paused"}
        if (not allowed or not self.dispatch_permitted or not self.active_guard.armed
                or self.options["control_mode"] != MODE_STANDALONE or boiler_error(self.options)
                or self.manual.hold.role or not plan.permits_write or plan.reason not in COMFORT
                or self.monitor.status != "normal" or base is None):
            trim.reset()
            return base
        offset = trim.update(now, self.monitor_source, self.monitor_report,
                             self.monitor.temperature_c, base)
        self.boiler_info = {"status": "steady", "room_c": trim.filtered, "offset_c": 0}
        return base + offset

    def boiler_result(self, base, actual):
        if self.boiler_info.get("status") == "steady" and actual is not None:
            delta = round(self.manual.celsius(actual) - self.manual.celsius(base), 4)
            if abs(delta) > 0.50001:
                return base
            self.boiler_info.update(offset_c=delta, status="adjusting" if delta else "steady")
            return actual
        return base

    def _recommendation(self, state, plan):
        attrs = state.attributes if state else {}
        unit = self.hass.config.units.temperature_unit
        convert = lambda value: TemperatureConverter.convert(value, UnitOfTemperature.CELSIUS, unit)
        requested = convert(plan.target_c) if plan.target_c is not None else None
        guard = self.options["pet_guard"]
        return protected_target(requested, attrs.get("min_temp"), attrs.get("max_temp"),
            resolve_primary_step(attrs.get("target_temp_step"), self.options.get("primary_step_c"), unit),
            lower=convert(self.options["protected_min_c"]) if guard else None,
            upper=convert(self.options["protected_max_c"]) if guard else None,
            available=state is not None and state.state not in ("unknown", "unavailable"))

    @property
    def active_guard(self):
        return self.emergency if self.options["control_mode"]=="emergency_only" else self.bridge.guard if self.bridge else self.coordinator.machine if self.coordinator else self.guard

    @property
    def master_enabled(self):
        return master_enabled(self.hass)

    @callback
    def pause_master(self):
        self.restart.cancel()
        self.boiler.reset()
        self.active_guard.stop("master_paused")
        self.emergency.stop("master_paused")
        self.trv.stop()
        self.circulation.stop()
        if self.coordinator:
            self.coordinator.failover.authorization.clear()
        if self.manual.hold.role:
            self.manual.hold.clear("master_paused")
        self.request()

    @property
    def configuration_current(self):
        return self.loaded_configuration == (dict(self.entry.data), dict(self.entry.options))

    @property
    def custom_condition_clear(self):
        """An explicitly configured permission must be satisfied even for frost."""
        entity=self.options.get("custom_enable_entity")
        return not entity or self.inputs.boolean(entity) is True

    @property
    def explicit_hold_clear(self):
        """An external suspend switch is not a temporary temperature override."""
        return self._state(self.options.get("hold_entity"),"off")=="off"

    @property
    def dispatch_permitted(self):
        return (self.master_enabled and not self.closed and not self.restart.stopping
                and self.configuration_current and self.external_controller_clear()
                and self.custom_condition_clear and self.explicit_hold_clear)

    def external_controller_clear(self):
        """An explicitly named legacy automation must be off in standalone mode."""
        entity=self.options.get("compatibility_automation_entity")
        if self.options["control_mode"]!=MODE_STANDALONE or not entity:
            return True
        state=self.hass.states.get(entity)
        return state is not None and state.state=="off"

    def native_continuity(self):
        """Advisory only: inspect native targets before maintenance or after disarm.

        No equipment writes, inferred physical activity or new permission.
        A known active opposite role is never a reason to start this role.
        """
        o=self.options
        if o["control_mode"]!=MODE_STANDALONE or o["season_strategy"]=="suspended":
            return []
        roles=self.coordinator.primary_roles if self.coordinator else {self.source:{"heat"}}
        season=self.coordinator._season()[0] if self.coordinator else (
            "summer" if o["season_strategy"]=="cooling" else "winter")
        seasonal_role={"winter":"heat","summer":"cool"}.get(season)
        if seasonal_role is not None and not any(seasonal_role in rs for rs in roles.values()):
            return []
        states={entity:self.hass.states.get(entity) for entity in roles}
        active={getattr(state,"state",None) for state in states.values()} & {"heat","cool"}
        result=[]
        for entity,rs in roles.items():
            state=states[entity]
            attrs=getattr(state,"attributes",{}) or {}
            mode=getattr(state,"state","unavailable")
            # Before weather initialization or in transition season, report
            # all-off/unknown equipment, but do not select a new operating role.
            role=seasonal_role
            if role is None:
                if mode in rs and mode in ("heat","cool"):
                    role=mode
                elif not active:
                    role=next(iter(rs)) if len(rs)==1 else "climate"
                else:
                    continue
            if role not in rs and role!="climate":
                continue
            target=finite_number(attrs.get("temperature"))
            target=TemperatureConverter.convert(target,self.unit,UnitOfTemperature.CELSIUS) if target is not None else None
            reason=None
            if mode in ("unknown","unavailable"):
                reason="native_state_unavailable"
            elif mode!=role:
                reason="native_mode_not_enabled"
            elif target is None:
                reason="native_target_unknown"
            elif o["pet_guard"] and (role=="heat" and target<o["protected_min_c"] or role=="cool" and target>o["protected_max_c"]):
                reason="native_target_outside_protection"
            if reason:
                result.append({"entity_id":entity,"role":role,"mode":mode,"target_c":target,
                    "assumed":bool(attrs.get("assumed_state")),"reason":reason})
        return result

    def maintenance_notice(self):
        """A warning before a planned reload, never an arming or dispatch gate."""
        if self.options["control_mode"]!=MODE_STANDALONE:
            return ""
        message="Saving pauses automatic control. Before saving, check the native appliance mode and target, and plan to rearm the zone and check its reserve."
        if self.native_continuity():
            message+=" Attention: the current reported seasonal appliance mode or target does not establish autonomous temperature protection. Restore a suitable native setting only after checking other controllers and opposite-mode equipment."
        return message

    def arm_refused(self,reason):
        self.last_arm_failure=reason
        return False

    @callback
    def arm(self, *, restoring=False):
        # Restoration runs inside an existing evaluation. Requeueing it on
        # refusal creates a hot loop without any new evidence; the regular
        # 30-second tick and equipment events already provide safe retries.
        self.last_arm_failure=None
        if not restoring:
            self.restart.cancel()
        if not self.dispatch_permitted:
            reason=("Global permission is off." if not self.master_enabled else
                    "Configuration is changing; wait for reload." if not self.configuration_current else
                    "The configured external controller is active or unavailable." if not self.external_controller_clear() else
                    "External control permission is off or unknown." if not self.custom_condition_clear else
                    "External pause is active or unknown." if not self.explicit_hold_clear else
                    "The zone is unloading or stopping.")
            return self.arm_refused(reason)
        if monotonic()-self.loaded_at<self.options["startup_delay_seconds"]:
            return self.arm_refused("The configured startup delay has not elapsed.")
        if self.options["control_mode"]=="emergency_only":
            self._refresh_monitor()
            self.dependency_report=live_dependencies(self.hass,_claims(self.options))
            self.last_audit=monotonic()
            result=self.emergency.arm()
            if not result:
                self.arm_refused("Emergency backup is not eligible: "+self.emergency.status.replace("_"," ")+".")
            if not restoring:
                self.request()
            return result
        state = self.hass.states.get(self.source)
        self._refresh_monitor()
        self._environment(state)
        plan = self._policy(apply_rhythm=self.options["equipment_mode"]!="cooling")
        if self.options.get("migration_review") and not self.options["migration_review_confirmed"]:
            return self.arm_refused("Migration review is not confirmed.")
        self.dependency_report=live_dependencies(self.hass,_claims(self.options))
        self.last_audit=monotonic()
        if self.dependency_report["references"] and not self.options["dependency_review_confirmed"]:
            return self.arm_refused("Equipment dependency review is not confirmed.")
        if self.bridge:
            if self.closed or self.coordinator or self.task is not None and not self.task.done():
                return False
            monitor=self._monitor()
            self.health.update(plan,monitor)
            if not self._bridge_allowed(plan,monitor):
                return False
            result=self.bridge.arm(self._recommendation(state,plan))
            if not restoring:
                self.request()
            return result
        if self.coordinator:
            if self.closed or self.options["control_mode"]!=MODE_STANDALONE or not restoring and self.task is not None and not self.task.done():
                return self.arm_refused("The zone is not in ready standalone control or an evaluation is in progress.")
            if not restoring and not self.coordinator.machine.armed:
                self.coordinator.heat_only=False
                self.coordinator.heat_only_since=None
                self.coordinator.reported_cooling_recovery=False
            result=self.coordinator.arm(plan,self._monitor())
            if result and self.coordinator.failover.fixed_heater_parallel and not (self.emergency.armed or self.emergency.arm()):
                cooling_off=all(self._state(entity)=="off" for entity,roles in self.coordinator.primary_roles.items() if "cool" in roles)
                reserve_waiting_for_cooling=(self.restart.reported_cooling_allowed
                    and self.emergency.resume_authorized and self.coordinator.fixed_reserve_off_fresh()
                    and self.emergency.eligible(require_cooling=False)
                    and all(self.restart.reported_cooler(entity,self.hass.states.get(entity))
                            for entity in self.coordinator.cooling_roles))
                if (not restoring and not self.restart.heat_only_allowed
                        or not self.coordinator.heat_only and not cooling_off and not reserve_waiting_for_cooling):
                    self.coordinator.machine.stop("backup_not_armed")
                    self.arm_refused("The stationary reserve could not be armed: "+self.emergency.status.replace("_"," ")+".")
                    result=False
                elif self.emergency.resume_authorized:
                    self.emergency.resume_requested=True
            if result:
                self.manual.reconcile_arm(state)
            if not restoring:
                self.request()
            return result
        if (self.closed or self.options["control_mode"] != MODE_STANDALONE
                or not self._eligible(state) or not self._peer_clear() or not plan.permits_write
                or conflicts(self.hass,self.entry,self.options)
                or not self._monitor_allows_write(self._monitor())
                or self._recommendation(state, plan).target is None
                or not restoring and self.task is not None and not self.task.done()):
            return False
        self.health.update(plan,self._monitor())
        if not self.health.power_ready or self.health.failed("heat"):
            return False
        if self.guard.armed:
            return False
        if not self.trv.arm():
            return False
        result = self.guard.arm(finite_number(state.attributes.get("temperature")))
        if result:
            self.manual.reconcile_arm(state)
        if not restoring:
            self.request()
        return result

    @callback
    def disarm(self, *, preserve_restart=False):
        if not preserve_restart:
            self.restart.cancel()
        self.boiler.reset()
        self.active_guard.stop()
        self.emergency.stop()
        self.trv.stop()
        if self.coordinator:
            self.coordinator.failover.authorization.clear()
        self.request()

    def _bridge_allowed(self,plan,monitor):
        return (self.options["control_mode"]=="compatibility" and self.coordinator is None
                and (not self.options.get("migration_review") or self.options["migration_review_confirmed"])
                and plan.permits_write and self._monitor_allows_write(monitor) and self._peer_clear()
                and self._state(self.source)=="heat"
                and self.health.power_ready and not self.health.failed("heat")
                and not conflicts(self.hass,self.entry,self.options))

    async def _run(self):
        while self.dirty and not self.closed:
            self.dirty = False
            async with self.lock:
                try:
                    await self._evaluate()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.active_guard.stop("evaluation_failed")
                    self.emergency.stop("evaluation_failed")
                    if self.restart.auto_requested:
                        await self.restart.block_auto("evaluation_failed")
                    else:
                        await self.restart.revoke()
                    await self._revoke_emergency_resume()
                    self.trv.stop()
                    self.circulation.stop()
                    if self.coordinator:
                        self.coordinator.failover.authorization.clear()
                    self.attrs.update({"armed":False,"control_status":"evaluation_failed","master_enabled":self.master_enabled})
                    _LOGGER.exception("Thermal Rhythm evaluation failed; control disarmed")
                    for listener in tuple(self.listeners):
                        try:
                            listener()
                        except Exception:
                            _LOGGER.exception("Thermal Rhythm listener failed")

    async def _revoke_emergency_resume(self):
        authorized=self.emergency.resume_authorized
        self.emergency.resume_authorized=False
        self.emergency.resume_requested=False
        if authorized and self.emergency.store is not None:
            await self.emergency.persist()

    async def _evaluate(self):
        if self.restart.stopping:
            return
        await self.restart.try_restore()
        await self.restart.try_initial_arm()
        self.restart.request_refresh()
        emergency_was_armed=self.emergency.armed
        if not self.master_enabled:
            self.active_guard.stop("master_paused")
            self.emergency.stop("master_paused")
            self.trv.stop()
            self.circulation.stop()
        if not self.configuration_current:
            self.active_guard.stop("configuration_changed")
            self.emergency.stop("configuration_changed")
            self.trv.stop()
            self.circulation.stop()
            if self.coordinator:
                self.coordinator.failover.authorization.clear()
        if not self.external_controller_clear():
            self.active_guard.stop("external_controller_active")
            self.emergency.stop("external_controller_active")
        if not self.custom_condition_clear or not self.explicit_hold_clear:
            reason="custom_condition_blocked" if not self.custom_condition_clear else "manual_hold"
            self.active_guard.stop(reason)
            self.emergency.stop(reason)
            self.trv.stop()
            self.circulation.stop()
        if not self.dispatch_permitted:
            # A temporary custom pause may suspend a saved Auto request but
            # does not itself revoke an independent reserve authorization.
            temporary_pause=(self.restart.auto_requested and self.master_enabled
                and self.configuration_current and self.external_controller_clear()
                and (not self.custom_condition_clear or not self.explicit_hold_clear))
            if temporary_pause and self.emergency.resume_authorized:
                self.emergency.resume_requested=True
            else:
                await self._revoke_emergency_resume()
        if (self.emergency.resume_requested and self.restart.ac_wait is None
                and self.restart.status!="heat_only_cooling_conflict" and self.dispatch_permitted
                and monotonic()-self.loaded_at>=self.options["startup_delay_seconds"]):
            if self.emergency.arm():
                self.emergency.restored_session=True
                self.emergency.resume_requested=False
        emergency_was_armed=emergency_was_armed or self.emergency.armed
        state = self.hass.states.get(self.source)
        attrs = state.attributes if state else {}
        observed = finite_number(attrs.get("temperature"))
        self._refresh_monitor()
        self._environment(state)
        plan = self._policy(apply_rhythm=self.options["equipment_mode"]!="cooling")
        self.unit = self.hass.config.units.temperature_unit
        base_plan=plan
        now = monotonic()
        if (self.coordinator and self.coordinator.failover.fixed_heater_parallel
                and self.emergency.restored_session and self.emergency.armed
                and self.emergency.resume_authorized and not self.coordinator.machine.armed
                and not self.options.get("resume_after_restart")
                and self.dispatch_permitted
                and (not self.options.get("migration_review") or self.options["migration_review_confirmed"])):
            dependencies=live_dependencies(self.hass,_claims(self.options))
            if not dependencies.get("unavailable_indexes") and (not dependencies["references"] or self.options["dependency_review_confirmed"]):
                if self.coordinator.arm(plan,self.monitor):
                    self.manual.reconcile_arm(state)
                    self.emergency.restored_session=False
        if not self.coordinator:
            self.health.update(plan,self.monitor,now=now)
        self.manual.update(plan,self.monitor)
        if (not self.bridge and not self.coordinator and self.guard.armed and self.guard.pending is None
                and self._eligible(state) and self._peer_clear() and self.health.power_ready and not self.health.failed("heat")
                and not conflicts(self.hass,self.entry,self.options) and not same(observed,self.guard.baseline)
                and self.manual.accept(state,"heat",observed,plan,self.monitor)):
            self.guard.baseline=observed
            self.guard.status="manual_override"
        elif (self.manual.enabled and not self.coordinator and self.guard.armed and self.guard.pending is None
                and self._eligible(state) and self.options["pet_guard"] and observed is not None
                and not same(observed,self.guard.baseline)
                and not self.options["protected_min_c"]<=self.manual.celsius(observed)<=self.options["protected_max_c"]):
            self.guard.stop("manual_protection_conflict")
            self.manual.hold.clear("manual_protection_conflict")
        if not self.coordinator and self.guard.armed and self.manual.hold.role=="heat":
            target=self.manual.target("heat",plan.target_c,plan,self.monitor)
            if not same(target,plan.target_c):
                plan=Policy(target,"manual_override" if self.manual.hold.status=="holding" else "manual_return",plan.permits_write)
        decision = self._recommendation(state, plan)
        comfort_target = decision.target
        if not self.coordinator and self.options["modulating_boiler"]:
            base = self.manual.celsius(comfort_target) if comfort_target is not None else None
            requested = self.boiler_target(plan, now, base)
            if requested != base:
                corrected = self._recommendation(state, Policy(requested, plan.reason, True))
                if self.boiler_result(comfort_target, corrected.target) != comfort_target:
                    decision = corrected
        self.value = decision.target
        if self.bridge:
            await self.bridge.evaluate(decision,now,self._bridge_allowed(plan,self.monitor))
        if (self.options["control_mode"]!="emergency_only" and self.active_guard.armed
                and self.options.get("migration_review") and not self.options["migration_review_confirmed"]):
            self.active_guard.stop("migration_review_required")
        if not self.bridge and not self.coordinator and self.guard.armed:
            if not self.health.power_ready or self.health.failed("heat"):
                self.guard.stop("equipment_health_suspended")
            elif conflicts(self.hass,self.entry,self.options):
                self.guard.stop("equipment_ownership_conflict")
            elif not self._eligible(state) or self.options["control_mode"] != MODE_STANDALONE:
                self.guard.stop("not_in_heat_mode")
            elif not self._peer_clear():
                self.guard.stop("cooling_peer_not_confirmed_off")
            elif not self._monitor_allows_write(self.monitor):
                self.guard.stop(self.monitor.status)
            elif not plan.permits_write or decision.target is None:
                self.guard.stop(plan.reason if not plan.permits_write else decision.reason)
            elif await self.trv.evaluate(state,self.monitor,plan,decision,now,True):
                pass
            elif self.dispatch_permitted and self.guard.armed and not conflicts(self.hass,self.entry,self.options) and self.guard.ready(decision.target, observed, now):
                # No await between the current-state check and service dispatch.
                try:
                    async with asyncio.timeout(30):
                        await self.hass.services.async_call("climate", "set_temperature",
                            {"entity_id": self.source, "temperature": decision.target}, blocking=True)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.guard.stop("command_failed")
                    _LOGGER.exception("Thermal Rhythm stopped after a failed temperature command")
        self.attrs = {
            "control_mode": self.options["control_mode"],
            "armed": self.active_guard.armed,
            "control_status": self.active_guard.status,
            "restart_resume_status": self.restart.status,
            "reason": plan.reason,
            "presence_waits": list(self.inputs.presence_waits) if plan.reason=="presence_unknown" else [],
            "input_issues": self.input_issues if plan.reason == "advanced_input_unknown" else [],
            "adaptive_reference_c": base_plan.target_c,
            "season_gate_mode":self.options["season_gate_mode"],
            "device_limit_reason": decision.reason,
            "source_entity": self.source,
            "source_hvac_mode": state.state if state else None,
            "observed_target": observed,
            "observed_target_low": finite_number(attrs.get("target_temp_low")),
            "observed_target_high": finite_number(attrs.get("target_temp_high")),
            "observed_room_temperature": finite_number(attrs.get("current_temperature")),
            "reference_temperature_c": self.options[CONF_REFERENCE_C],
            "requested_temperature_c": plan.target_c,
            "comfort_targets": {"heat":{self.source:comfort_target}} if not self.coordinator and plan.permits_write and decision.target is not None else {},
            "comfort_roles": ["heat"] if not self.coordinator and plan.permits_write and decision.target is not None else [],
            "pet_guard": self.options["pet_guard"],
            "pet_guard_cross_season": self.options["pet_guard_cross_season"],
            "protected_min_c": self.options["protected_min_c"],
            "protected_max_c": self.options["protected_max_c"],
            "independent_temperature_c": self.monitor.temperature_c,
            "independent_temperature_source": self.monitor_source,
            "using_fallback_temperature": bool(self.monitor_source and self.monitor_source==self.options.get("room_temperature_fallback_entity")),
            "monitor_status": self.monitor.status,
            "monitor_allows_control": self._monitor_allows_write(self.monitor),
            "outdoor_temperature_c": self.outdoor_c,
            "outdoor_smoothed_c": self.outdoor_season.average,
            "weather_season_preference": self.weather_preference,
            "ventilation_suspected": self.ventilation.suspected,
            "ventilation_reason": self.ventilation.reason,
            "cooling_peer_clear": self._peer_clear(),
        }
        if self.coordinator:
            scoped=await self.coordinator.evaluate(plan,self.monitor)
            self.attrs.update(scoped)
            mode=self.options["equipment_mode"]
            self.value=(scoped["cooling_targets"] if mode=="cooling" else scoped["heating_targets"]).get(self.source)
        if self.options["modulating_boiler"]:
            if not self.active_guard.armed:
                self.boiler.reset()
                self.boiler_info = {"status": "paused"}
            action = attrs.get("hvac_action") if state and state.state in ("heat", "off") else None
            self.attrs["boiler_control"] = {**self.boiler_info, **self.heating_periods.observe(action, now)}
        if not self.guard.armed:
            self.trv.stop()
        self.attrs.update(self.trv.diagnostics(state,self.monitor,plan,dt_util.now()))
        if self.last_audit is None or now-self.last_audit>=300:
            previous={(r["entity_id"],r["consumer"]) for r in self.dependency_report["references"]}
            self.dependency_report=live_dependencies(self.hass,_claims(self.options))
            current={(r["entity_id"],r["consumer"]) for r in self.dependency_report["references"]}
            if self.circulation.armed and current-previous:
                self.circulation.stop()
            if self.active_guard.armed and current-previous:
                self.active_guard.stop("new_external_dependency")
                self.trv.stop()
                self.attrs["armed"]=False
                self.attrs["control_status"]="new_external_dependency"
            self.last_audit=now
        self.attrs["dependency_audit"]=self.dependency_report
        self.attrs["compatibility_controller"]=self.options["compatibility_controller"] if self.bridge else None
        self.attrs.update(await self.circulation.evaluate(plan,self.monitor,now))
        phase=self.attrs.get("failover_phase","normal")
        if self.options["control_mode"]=="emergency_only":
            await self.emergency.evaluate(self.monitor)
            self.attrs.update(armed=self.emergency.armed,control_status=self.emergency.status,
                emergency_backup_status=self.emergency.status)
        elif self.coordinator and self.coordinator.failover.fixed_heater_parallel:
            if not self.coordinator.machine.armed and not self.emergency.restored_session:
                managed=(self.emergency.fixed_failover.owned or self.emergency.fixed_failover.start_pending
                         or self.emergency.fixed_failover.stop_pending)
                independent_fault=(self.restart.durable and self.restart.enabled
                    and self.active_guard.status in ("primary_fault","fault_during_pending_command",
                        "power_interrupted_command","health_evidence_unknown","restart_storage_unavailable",
                        "waiting_for_room_evidence","ack_timeout","command_failed",
                        "reported_cooler_unavailable")
                    and not self.coordinator.ownership_conflict())
                if (self.emergency.armed and self.emergency.resume_authorized
                        and self.dispatch_permitted
                        and (independent_fault or managed and self.monitor.temperature_c is None)):
                    # A primary fault or missing room evidence is not a
                    # revocation of separately authorized reserve control.
                    self.emergency.restored_session=True
                else:
                    self.emergency.stop("primary_control_disarmed")
            await self.emergency.evaluate(self.monitor)
            self.attrs["emergency_backup_status"]=self.emergency.status
        if emergency_was_armed and not self.emergency.armed and self.restart.ac_wait is None:
            if (self.restart.auto_requested and self.emergency.resume_requested
                    and self.master_enabled and self.configuration_current and self.external_controller_clear()
                    and (not self.custom_condition_clear or not self.explicit_hold_clear)):
                pass
            else:
                await self._revoke_emergency_resume()
        if self.options.get("emergency_fixed_heater"):
            self.attrs["backup_wait_seconds"]=self.emergency.fixed_wait_seconds
            self.attrs["backup_requested_target"]=self.emergency.heat_target
        season=self.coordinator._season()[0] if self.coordinator else "unknown"
        backup_selected=bool(self.coordinator and self.coordinator.failover.selected)
        # Only the first automatic recovery gets a startup allowance. Never
        # modify the guard, ownership, rearm checks, or subsequent fault timers.
        check_time=monotonic()
        if self.active_guard.armed or not self.restart.recovery_in_progress():
            self.initial_recovery=False
        legacy_id=self.options.get("compatibility_automation_entity")
        legacy_state=self.hass.states.get(legacy_id) if legacy_id else None
        legacy=getattr(legacy_state,"state","unavailable") if legacy_id else "off"
        guard,startup=startup_reporting(check_time-self.loaded_at if self.initial_recovery else None,
            legacy,self.restart.status,self.active_guard.status,bool(self.attrs["presence_waits"]))
        severity,reason=self.health.severity(self.monitor,phase,self.active_guard.armed,guard,
            season=season,backup_selected=backup_selected)
        recovery_waiting=self.restart.recovery_waiting(check_time)
        if (startup and startup!="overdue" and severity in ("normal","information")
                and not self.restart.unavailable_native_heating()
                and not self.restart.unavailable_reported_cooling()):
            recovery_waiting=False
        self.attrs["startup_phase"]=startup
        saved_conflict=(self.restart.status=="heat_only_cooling_conflict" and not self.active_guard.armed
            and self.restart.auto_requested and legacy=="off")
        if self.active_guard.status=="heat_only_cooling_conflict" or (saved_conflict and severity not in ("critical","emergency")):
            severity,reason="critical","heat_only_cooling_conflict"
        elif self.restart.durable and self.active_guard.status=="restart_storage_unavailable":
            severity,reason="critical","primary_restart_storage_unavailable"
        elif severity not in ("critical","emergency") and self.restart.durable and not self.active_guard.armed and self.restart.status in ("unresolved_command","unresolved_recovery","storage_unavailable"):
            severity,reason="critical","primary_restart_"+self.restart.status
        elif (severity not in ("critical","emergency") and self.restart.durable
                and not self.active_guard.armed and self.restart.status=="checkpoint_changed"):
            severity,reason="warning","primary_restart_checkpoint_changed"
        elif (self.initial_recovery and legacy=="on" and severity not in ("critical","emergency")):
            severity,reason="warning","external_controller_active"
        elif (startup=="overdue" and severity in ("normal","information")
                and not self.restart.unavailable_native_heating() and not self.restart.unavailable_reported_cooling()):
            severity,reason="warning","startup_recovery_overdue"
        elif severity not in ("critical","emergency") and recovery_waiting and reason!="external_controller_active":
            severity,reason="warning",("primary_restart_heater_unavailable" if self.restart.unavailable_native_heating()
                else "primary_restart_waiting_for_cooling_reconciliation" if self.restart.unavailable_reported_cooling()
                else "primary_restart_"+self.restart.status)
        elif severity not in ("critical","emergency") and self.coordinator and self.coordinator.heat_only and self.active_guard.armed:
            # Working heating in winter is not itself a failure. Keep the
            # limitation visible in the dashboard and preserve real warnings.
            if season=="winter" and severity in ("normal","information"):
                severity,reason="normal","normal"
            elif season!="winter" and not (self.restart.reported_cooling_allowed and self.restart.recovery_in_progress() and not recovery_waiting):
                severity,reason="warning","primary_heat_only_recovery"
        elif severity not in ("critical","emergency") and self.coordinator and self.coordinator.reported_cooling_recovery and self.active_guard.armed and not self.restart.reported_cooling_allowed:
            severity,reason="warning","reported_cooling_recovery"
        elif severity not in ("critical","emergency") and self.restart.durable and self.active_guard.armed and not self.emergency.armed:
            if not (self.restart.reported_cooling_allowed and self.emergency.resume_authorized
                    and self.coordinator.fixed_reserve_off_fresh()
                    and self.coordinator.cooling_conflict()
                    and self.emergency.eligible(require_cooling=False)):
                severity,reason="warning","reserve_not_ready"
        if (self.options["control_mode"]=="emergency_only" or self.coordinator and self.coordinator.failover.fixed_heater_parallel) and self.emergency.status in ("inputs_unknown","off_attempt_unconfirmed","heat_attempt_unconfirmed","stop_attempt_unconfirmed","previous_attempt_unconfirmed","emergency_external_change","emergency_attempt_expired","emergency_command_failed","emergency_conditions_unavailable","storage_unavailable","unsupported_backup_target"):
            reserve_in_use=(self.emergency.attempt.attempt_recorded or self.emergency.fixed_failover.owned
                            or self.emergency.fixed_failover.start_pending or self.emergency.fixed_failover.stop_pending)
            idle_reserve_unavailable=(self.restart.auto_requested and self.restart.durable
                and self.emergency.status in ("inputs_unknown","emergency_conditions_unavailable")
                and not reserve_in_use)
            if idle_reserve_unavailable:
                if severity not in ("critical","emergency"):
                    severity,reason="warning","reserve_not_ready"
            else:
                severity,reason="critical",self.emergency.status
        outlet_evidence="not_configured"
        if self.options.get("backup_outlet_temperature_entity"):
            from .resilience import outlet_heat_evidence
            max_age=self.options["activity_max_age_minutes"]*60
            outlet,outlet_time=self._temperature_report(self.options["backup_outlet_temperature_entity"],max_age)
            room,room_time=self._temperature_report(self.monitor_source,max_age)
            outlet_evidence=outlet_heat_evidence(outlet,room,outlet_report=outlet_time,room_report=room_time,
                now=dt_util.utcnow().timestamp(),max_age=max_age,minimum_delta=self.options["backup_outlet_delta_c"])
        if (self.options["control_mode"]=="emergency_only" and self.emergency.status=="heat_attempt_unconfirmed"
                and outlet_evidence=="warm_air_suggested"):
            severity,reason="critical","heat_attempt_warm_air_suggested"
        # During the retry interval, do not page about ordinary startup or
        # primary communication/acknowledgement issues. Measured protection
        # breaches, physical conflicts and unresolved commands retain priority.
        if (self.restart.recovery_in_progress()
                and not recovery_waiting and severity in ("warning","information")
                and reason in ("equipment_failed","equipment_suspect","manual_intervention","health_evidence_unknown",
                               "command_failed","ack_timeout","fault_during_pending_command","power_interrupted_command",
                               "primary_fault","startup_grace","power_unknown")):
            severity,reason="normal","normal"
        self.attrs.update({"equipment_health":self.health.details(),"equipment_evidence":self.health.evidence,
            "power_status":self.health.power_status,
            "resilience_severity":severity,"resilience_reason":reason,"backup_outlet_heat_evidence":outlet_evidence,
            "restart_wait_detail":self.restart.wait_detail(),
            "incident_reserve_in_use":bool(self.emergency.attempt.attempt_recorded or self.emergency.fixed_failover.owned
                or self.emergency.fixed_failover.start_pending or self.emergency.fixed_failover.stop_pending),
            "incident_inactive_backup":"backup_heat" if season=="summer" and not backup_selected else None})
        self.attrs["master_enabled"]=self.master_enabled
        self.incidents.submit(self.attrs,self.monitor)
        if not self.active_guard.armed and self.active_guard.status in ("external_change","ack_timeout","external_hvac_conflict","new_external_dependency") and self.manual.hold.role:
            self.manual.hold.clear("cancelled_control_conflict")
        self.attrs.update(self.manual.details())
        local_now=dt_util.now()
        self.attrs["next_schedule_point"]=self.manual.next_schedule_point(local_now) if base_plan.permits_write and self.options["control_mode"]!="emergency_only" else None
        self.attrs["next_schedule_targets_c"]=self.manual.next_schedule_targets(local_now,self.attrs["next_schedule_point"])
        if (self.restart.durable and not self.restart.stopping and not self.active_guard.armed
                and self.restart.status in ("checkpoint_saved","command_pending","restored","restored_heat_only")):
            transient_fault=(self.active_guard.status in ("primary_fault","fault_during_pending_command",
                "power_interrupted_command","health_evidence_unknown","ack_timeout","command_failed","reported_cooler_unavailable")
                or self.active_guard.status=="scope_suspended" and (self.monitor.temperature_c is None
                    and base_plan.permits_write or self.restart.auto_requested
                    and not self.coordinator.ownership_conflict())
                or self.restart.auto_requested and self.active_guard.status in ("custom_condition_blocked","manual_hold"))
            if not (transient_fault and (self.dispatch_permitted or self.restart.auto_requested
                    and self.master_enabled and self.configuration_current and self.external_controller_clear())
                    and not self.coordinator.ownership_conflict()
                    and await self.restart.defer_after_fault()):
                if self.restart.auto_requested and self.master_enabled and self.configuration_current:
                    await self.restart.block_auto(self.active_guard.status)
                else:
                    await self.restart.revoke()
        await self.manual.save()
        for listener in tuple(self.listeners):
            try:
                listener()
            except Exception:
                _LOGGER.exception("Thermal Rhythm listener failed")
