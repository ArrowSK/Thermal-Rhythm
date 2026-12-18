"""Local admin-only panel API. No device services exposed here."""
from pathlib import Path
from datetime import date,timedelta
import probatio as vol
from homeassistant.components import websocket_api,frontend
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers import entity_registry as er
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.util import dt as dt_util
from .const import DOMAIN
from .curve_editor import preview_curve,validate_curve
from .rhythm import parse_anchor
from .sensor import household_context

PATH="/thermal_rhythm/frontend-v132.js"
LEGACY_PATHS=("/thermal_rhythm/frontend-v131.js","/thermal_rhythm/frontend-v130.js","/thermal_rhythm/frontend-v1217.js","/thermal_rhythm/frontend-v1213.js","/thermal_rhythm/frontend-v1212.js","/thermal_rhythm/frontend-v1211.js","/thermal_rhythm/frontend-v1210.js","/thermal_rhythm/frontend-v128.js","/thermal_rhythm/frontend-v127.js","/thermal_rhythm/frontend-v126.js","/thermal_rhythm/frontend-v125.js","/thermal_rhythm/frontend-v122.js","/thermal_rhythm/frontend-v121.js","/thermal_rhythm/frontend-v111.js","/thermal_rhythm/frontend-v110.js","/thermal_rhythm/frontend-v100.js","/thermal_rhythm/frontend-v0916.js","/thermal_rhythm/frontend-v0915.js","/thermal_rhythm/frontend-v0914.js","/thermal_rhythm/frontend-v0913.js","/thermal_rhythm/frontend-v0912.js","/thermal_rhythm/frontend-v0911.js","/thermal_rhythm/frontend-v0910.js","/thermal_rhythm/frontend-v098.js","/thermal_rhythm/frontend-v096.js","/thermal_rhythm/frontend-v095.js","/thermal_rhythm/frontend-v093.js","/thermal_rhythm/frontend-v092.js","/thermal_rhythm/frontend-v060.js","/thermal_rhythm/frontend-v061.js","/thermal_rhythm/frontend-v062.js","/thermal_rhythm/frontend-v090ui.js")

def _zone(hass,entry_id):
    entry=hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain!=DOMAIN or not getattr(entry,"runtime_data",None):
        return None
    return entry.runtime_data

@websocket_api.websocket_command({"type":"thermal_rhythm/zones"})
@websocket_api.require_admin
def zones(hass,connection,msg):
    result=[]
    registry=er.async_get(hass)
    for entry in hass.config_entries.async_entries(DOMAIN):
        z=_zone(hass,entry.entry_id)
        if z is None or z.closed:
            continue
        a=z.attrs
        result.append({**household_context(z),"id":entry.entry_id,"title":entry.title,"source":z.source,
            "household_status_entity":registry.async_get_entity_id("sensor",DOMAIN,f"{entry.entry_id}_household_status"),
            "additional_heating_entities":z.options.get("additional_heating_entities",[]),
            "additional_cooling_entities":z.options.get("additional_cooling_entities",[]),
            "mode":z.options["equipment_mode"],"control_mode":z.options["control_mode"],
            "target":z.value,"unit":str(z.unit),"armed":z.active_guard.armed,
            "indoor":z.monitor.temperature_c,"outdoor":z.outdoor_c,
            "reason":a.get("reason"),"input_issues":a.get("input_issues",[]),"device_limit_reason":a.get("device_limit_reason"),"status":a.get("control_status"),
            "manual_override":z.manual.details(),"adaptive_reference_c":a.get("adaptive_reference_c"),
            "season_gate_mode":z.options["season_gate_mode"],
            "master_enabled":z.master_enabled,"incident":z.incidents.details(),
            "health":a.get("resilience_severity"),"health_reason":a.get("resilience_reason"),
            "season":a.get("weather_season_preference"),"fan_status":a.get("fan_status",{}),
            "fan_reason":a.get("fan_reason"),"migration_review":z.options.get("migration_review",[]),
            "dependencies":a.get("dependency_audit",{}),
            "requested_hvac_mode":a.get("requested_hvac_mode"),
            "heat_start_threshold_c":a.get("heat_start_threshold_c"),
            "boiler_control":a.get("boiler_control"),
            "native_standby_policy":a.get("native_standby_policy"),
            "heat_only_recovery":a.get("heat_only_recovery") is True,
            "reported_cooling_recovery":a.get("reported_cooling_recovery") is True,
            "reported_cooling_policy":z.restart.reported_cooling_allowed,
            "pet_guard":z.options["pet_guard"],"pet_guard_cross_season":z.options["pet_guard_cross_season"],
            "protected_min":z.options["protected_min_c"],
            "protected_max":z.options["protected_max_c"],"dynamic_inputs":any(z.options.get(k) for k in
                ("wake_entity","bed_entity","comfort_temperature_entity","eco_temperature_entity","schedule_entity","schedule_entities"))})
    connection.send_result(msg["id"],result)

@websocket_api.websocket_command({"type":"thermal_rhythm/curve",vol.Required("entry_id"):str,vol.Optional("patch"):dict,vol.Optional("weekday"):int,vol.Optional("date"):str})
@websocket_api.require_admin
def curve(hass,connection,msg):
    z=_zone(hass,msg["entry_id"])
    if z is None or z.closed:
        connection.send_error(msg["id"],"not_found","Zone unavailable")
        return
    try:
        local_now=dt_util.now()
        day=local_now.date()
        if "date" in msg:
            if "weekday" in msg:
                raise ValueError("Choose a date or a weekday")
            day=date.fromisoformat(msg["date"])
            if day.isoformat()!=msg["date"] or not 2000<=day.year<=2100:
                raise ValueError("Invalid preview date")
        elif "weekday" in msg:
            weekday=msg["weekday"]
            if type(weekday) is not int or not 0<=weekday<=6:
                raise ValueError("Invalid weekday")
            day=day+timedelta(days=(weekday-day.weekday())%7)
        result=preview_curve(z.options,msg.get("patch",{}),day,timezone_info=local_now.tzinfo)
        result["preview_date"]=day.isoformat()
        alarm_entity=z.options.get("wake_entity")
        if alarm_entity and result["settings"]["rhythm_enabled"]:
            try:
                alarm=parse_anchor(z._state(alarm_entity))
                adjusted=preview_curve(z.options,msg.get("patch",{}),day,alarm,timezone_info=local_now.tzinfo)
                strict=preview_curve(z.options,msg.get("patch",{}),day,alarm,timezone_info=local_now.tzinfo,strict_dated_overrides=True)
                result["alarm_points"]=adjusted["points"]
                result["alarm_description"]=("Alarm helper: " + (alarm.day.isoformat()+" " if alarm.day else "daily ") + alarm.clock.strftime("%H:%M"))
                mode=z.options["equipment_mode"]
                if any((mode!="cooling" and point["heat"] is None) or (mode!="heating" and point["cool"] is None) for point in strict["points"] if not point.get("skipped")):
                    if any((mode!="cooling" and point["heat"] is None) or (mode!="heating" and point["cool"] is None) for point in adjusted["points"] if not point.get("skipped")):
                        result["alarm_description"]+=". Alarm-adjusted curve unavailable: check for overlapping schedule points."
                    else:
                        result["alarm_description"]+=". The alarm conflicts with a schedule point; the usual schedule is used until the conflict is resolved."
                elif alarm.day is not None and abs((alarm.day-day).days)>1:
                    # A dated anchor farther away cannot affect this day or an
                    # overnight transition into it; do not infer equality from
                    # the chart's sampled points.
                    result["alarm_description"]+=". No change to the usual schedule on this date."
                elif adjusted.get("alarm_shifted_points"):
                    result["alarm_shifted_points"]=adjusted["alarm_shifted_points"]
                    result["alarm_description"]+=". Nearby schedule points move with the alarm: "+", ".join(p["from"][:5]+" → "+p["to"][:5] for p in adjusted["alarm_shifted_points"])+"."
            except (TypeError,ValueError,OverflowError):
                result["alarm_description"]="Alarm unavailable or invalid; usual schedule shown."
        elif result["settings"]["rhythm_enabled"]:
            result["alarm_description"]="No alarm linked to this zone; the usual schedule is shown."

    except (ValueError,TypeError,KeyError) as err:
        connection.send_error(msg["id"],"invalid_curve",str(err))
        return
    connection.send_result(msg["id"],result)

@websocket_api.websocket_command({"type":"thermal_rhythm/save_curve",vol.Required("entry_id"):str,
    vol.Required("patch"):dict,vol.Required("original"):dict})
@websocket_api.require_admin
@websocket_api.async_response
async def save_curve(hass,connection,msg):
    from .household_preferences import apply_validated_changes_locked
    z=_zone(hass,msg["entry_id"])
    if z is None or z.closed:
        connection.send_error(msg["id"],"not_found","Zone unavailable")
        return
    async with z.lock:
        if z.closed or not z.configuration_current or z.restart.stopping:
            connection.send_error(msg["id"],"stale","Configuration changed; reload the editor")
            return
        try:
            current=validate_curve(z.options,{},preview_warnings=[])
            if msg["original"]!=current:
                connection.send_error(msg["id"],"stale","Settings changed; reload the editor")
                return
            warnings=[]
            patch=validate_curve(z.options,msg["patch"],preview_warnings=warnings)
            # Do not silently relax the active coordinator's curve validation.
            if z.options["control_mode"] not in ("observe","emergency_only"):
                validate_curve(z.options,msg["patch"])
            changes={k:v for k,v in patch.items() if z.options.get(k)!=v}
            if changes:
                await apply_validated_changes_locked(z,changes)
        except (ValueError,TypeError,KeyError) as err:
            connection.send_error(msg["id"],"invalid_curve",str(err))
            return
    connection.send_result(msg["id"],{"saved":True,"settings":patch,"warnings":warnings})

@websocket_api.websocket_command({"type":"thermal_rhythm/save_preferences",vol.Required("entry_id"):str,
    vol.Required("original"):dict,vol.Required("patch"):dict})
@websocket_api.require_admin
@websocket_api.async_response
async def save_preferences(hass,connection,msg):
    from .household_preferences import apply_preferences
    z=_zone(hass,msg["entry_id"])
    if z is None or z.closed:
        connection.send_error(msg["id"],"not_found","Zone unavailable")
        return
    try:
        result=await apply_preferences(z,msg["original"],msg["patch"])
    except (ValueError,TypeError,KeyError) as err:
        connection.send_error(msg["id"],"invalid_preferences",str(err))
        return
    connection.send_result(msg["id"],{"saved":True,"settings":result})

@websocket_api.websocket_command({"type":"thermal_rhythm/resume_adaptive",vol.Required("entry_id"):str})
@websocket_api.require_admin
@websocket_api.async_response
async def resume_adaptive(hass,connection,msg):
    z=_zone(hass,msg["entry_id"])
    if z is None or z.closed:
        connection.send_error(msg["id"],"not_found","Zone unavailable")
        return
    await z.manual.resume()
    connection.send_result(msg["id"],{"cancelled":True})

@websocket_api.websocket_command({"type":"thermal_rhythm/dashboard_spec"})
@websocket_api.require_admin
def dashboard(hass,connection,msg):
    from .dashboard import dashboard_spec
    connection.send_result(msg["id"],dashboard_spec(hass))

@websocket_api.websocket_command({"type":"thermal_rhythm/test_notifications",vol.Required("entry_id"):str})
@websocket_api.require_admin
@websocket_api.async_response
async def test_notifications(hass,connection,msg):
    z=_zone(hass,msg["entry_id"])
    if z is None or z.closed:
        connection.send_error(msg["id"],"not_found","Zone unavailable")
        return
    try:
        result=await z.incidents.test()
    except ValueError as err:
        connection.send_error(msg["id"],"test_unavailable",str(err))
        return
    connection.send_result(msg["id"],result)

async def _dashboard_ready(hass):
    """Hide the bootstrap panel only after the combined dashboard is usable."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    from .dashboard import DASHBOARD_PATH
    try:
        data=hass.data[LOVELACE_DATA]
        await data.resources.async_get_info()
        if not any(item.get("url")==PATH for item in data.resources.async_items()):
            return False
        config=await data.dashboards[DASHBOARD_PATH].async_load(False)
        return any(view.get("path")=="configuration" and any(
            card.get("type")=="custom:thermal-rhythm-admin-card"
            for card in view.get("cards",[]) if isinstance(card,dict))
            for view in config.get("views",[]) if isinstance(view,dict))
    except (HomeAssistantError,KeyError,AttributeError,TypeError,ValueError):
        return False

async def _register_panel(hass,hidden):
    await async_register_panel(hass,frontend_url_path=DOMAIN,webcomponent_name="thermal-rhythm-panel",
        sidebar_title=None if hidden else "Thermal Rhythm",
        sidebar_icon=None if hidden else "mdi:thermometer-auto",
        module_url=PATH,require_admin=True,embed_iframe=False,trust_external=False)

async def async_hide_bootstrap_panel(hass):
    """Hide the bootstrap sidebar entry when the combined dashboard is ready."""
    if not await _dashboard_ready(hass):
        return False
    frontend.async_remove_panel(hass,DOMAIN,warn_if_unknown=False)
    try:
        await _register_panel(hass,True)
    except Exception:
        await _register_panel(hass,False)
        raise
    return True


@websocket_api.websocket_command({"type":"thermal_rhythm/finish_dashboard"})
@websocket_api.require_admin
@websocket_api.async_response
async def finish_dashboard(hass,connection,msg):
    if not await async_hide_bootstrap_panel(hass):
        connection.send_error(msg["id"],"dashboard_not_ready","Configuration tab or resource is missing")
        return
    connection.send_result(msg["id"],{"sidebar_hidden":True})

async def async_setup_panel(hass):
    marker=hass.data.setdefault(DOMAIN+"_panel",{})
    if not marker.get("registered"):
        await hass.http.async_register_static_paths([StaticPathConfig(url,str(Path(__file__).parent/"frontend.js"),False) for url in (PATH,*LEGACY_PATHS)])
        for handler in (zones,curve,save_curve,save_preferences,resume_adaptive,dashboard,test_notifications,finish_dashboard):
            websocket_api.async_register_command(hass,handler)
        from .dashboard_update import async_refresh_dashboard
        async_at_started(hass, async_refresh_dashboard)
        marker["registered"]=True
    if not frontend.async_panel_exists(hass,DOMAIN):
        await _register_panel(hass,await _dashboard_ready(hass))
