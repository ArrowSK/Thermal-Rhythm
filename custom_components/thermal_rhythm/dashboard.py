"""Native household Lovelace views generated from the loaded zones."""
from homeassistant.helpers import entity_registry as er
from .const import DOMAIN
from .master import KEY

DASHBOARD_PATH="thermal-rhythm-climate"

def dashboard_spec(hass, *, legacy=False, previous=False, prior_127=False, prior_131=False):
    manager=hass.data[KEY]
    master=manager.entity.entity_id
    registry=er.async_get(hass)
    overview = [
        {"type": "markdown", "content": (
            "## Your home\n"
            "The main switch allows armed zones to make automatic changes. Monitoring zones "
            "do not control equipment. Pausing automatic control does not turn appliances off."
            if legacy else
            "The global switch permits armed zones to make requests; it does not arm them or turn appliances off. "
            "Check the zone card to see what is actually authorised.\n\n"
            f"[Climate settings](/{DASHBOARD_PATH}/configuration) · "
            f"[Appliance controls](/{DASHBOARD_PATH}/equipment)"
        )},
        {"type": "entities", "title": "Automatic climate management" if legacy else "Control permissions", "show_header_toggle": False,
         "entities": [{"entity": master, "name": "Allow automatic control" if legacy else "Global automatic control permission"}]},
    ]
    health=[]
    history=[]
    equipment=[{"type":"markdown","content":("Native appliance controls are separate from Thermal Rhythm. Changing equipment modes here may suspend automatic management. Use the Overview for everyday operation." if legacy else "## Your equipment\nMode, target and measured temperature are separate. Native controls are for direct appliance changes, which may be overridden by the existing controller or pause Thermal Rhythm. Check Overview before rearming.")}]
    shown_equipment=set()
    thermostats=[]
    entries = hass.config_entries.async_entries(DOMAIN)
    for entry in entries:
        z=getattr(entry,"runtime_data",None)
        if z is None or z.closed:
            continue
        def entity(domain,suffix):
            return registry.async_get_entity_id(domain,DOMAIN,f"{entry.entry_id}_{suffix}")
        def row(eid,name):
            return {"entity":eid,"name":name}
        def available(eid):
            return eid and hass.states.get(eid) is not None
        status=entity("sensor","household_status")
        indoor=z.options.get("room_temperature_entity")
        target=entity("sensor","recommended_temperature")
        cool=entity("sensor","recommended_cooling_temperature")
        control=entity("switch","heating_control")
        resume=entity("button","resume_adaptive")
        overview.append({"type":"custom:thermal-rhythm-household-card",
            "name":("Home climate" if len(entries)==1 else f"Climate · {entry.title}") if z.options.get("equipment_mode") == "combined" else entry.title,"indoor":indoor,"status":status,"heat":target,"source":z.source,
            "cool_sources":z.options.get("additional_cooling_entities",[]),
            "cool":cool,"master":master,"zone_control":control,
            "heat_control":entity("number","temporary_target_heat"),
            "cool_control":entity("number","temporary_target_cool")})
        if not legacy and not previous:
            thermostats.append(dict(overview[-1]))
        controls = [(control, "Allow backup heating" if not legacy and z.options.get("control_mode")=="emergency_only" else "Automatic control for this room"), (resume, "Resume schedule")]
        if legacy:
            controls[:0] = [(status, "Climate status"), (indoor, "Room temperature"),
                            (target, "Scheduled / effective target"), (cool, "Cooling target")]
        rows = [row(e, n) for e, n in controls if available(e)]
        # Expose an everyday native dial only when a verified standalone manual hold
        # can accept changes. Never add direct HVAC mode features here.
        # Use the configured scope rather than discovering every climate entity:
        # multiple integrations can expose the same physical device.
        scoped=[z.source]
        if z.coordinator:
            scoped.extend(z.coordinator.primary_roles)
        if not legacy:
            scoped.extend(z.options.get(key) for key in ("backup_heat_entity","backup_cool_entity") if z.options.get(key))
        for appliance in scoped:
            if appliance in shown_equipment or not available(appliance):
                continue
            shown_equipment.add(appliance)
            appliance_state=hass.states.get(appliance)
            name=appliance_state.attributes.get("friendly_name") or appliance
            equipment.append({"type":"thermostat","entity":appliance,
                "name":name+" — appliance control","show_current_as_primary":True} if legacy else
                {"type":"custom:thermal-rhythm-equipment-card","entity":appliance,"name":name})
        if (legacy or previous or prior_127) and (available(z.source) and z.options["control_mode"]=="standalone" and z.options["manual_override_enabled"]
                and z.options["manual_override_verified"] and z.options["equipment_mode"]=="heating" and not z.coordinator):
            overview.append({"type":"conditional","conditions":[{"condition":"state","entity":master,"state":"on"},
                {"condition":"state","entity":control,"state":"on"},{"condition":"state","entity":z.source,"state":"heat"}],
                "card":{"type":"thermostat","entity":z.source,"name":entry.title+" — adjust temperature","show_current_as_primary":True}} if available(control) else {"type":"markdown","content":"Automatic temperature adjustments are not available until this room is configured."})
        elif (legacy or previous or prior_127) and z.coordinator and (legacy or z.options["control_mode"]=="standalone") and any(entity("number","temporary_target_"+role) for role in ("heat","cool")):
            controls=[row(e,n) for e,n in ((entity("number","temporary_target_heat"),"Temporary heating target"),
                (entity("number","temporary_target_cool"),"Temporary cooling target")) if available(e)]
            if controls:
                overview.append({"type":"entities","title":entry.title+" — adjust temperature","show_header_toggle":False,"entities":controls})
        elif legacy and available(z.source):
            overview.append({"type":"markdown","content":"Use Equipment for native thermostat adjustments. Temporary adaptive holds require verified manual control."})
        if rows and (legacy or previous or prior_127):
            overview.append({"type":"entities","title":entry.title,"show_header_toggle":False,"entities":rows})
        incident=entity("sensor","incident")
        eq=entity("sensor","equipment_health")
        ids=[row(e,n) for e,n in ((incident,"Active incident"),(eq,"Equipment health"),(entity("button","incident_ack"),"Acknowledge" if legacy else "Acknowledge warning"),
            (entity("button","incident_snooze"),"Snooze reminders"),(entity("binary_sensor","temperature_low"),"Temperature too low"),
            (entity("binary_sensor","temperature_high"),"Temperature too high"),(entity("binary_sensor","temperature_fault"),"Sensor problem")) if available(e)]
        if ids:
            if legacy:
                health.append({"type":"entities","title":entry.title,"show_header_toggle":False,"entities":ids})
            else:
                health.append({"type":"custom:thermal-rhythm-health-card","name":entry.title,
                               "status":status,"incident":incident,"equipment":eq,
                               "ack":entity("button","incident_ack"),"snooze":entity("button","incident_snooze")})
                temperature_rows=[{**item,"name":"Room temperature sensor fault" if item["name"]=="Sensor problem" else item["name"]}
                                  for item in ids if item["name"] in ("Temperature too low","Temperature too high","Sensor problem")]
                if temperature_rows:
                    health.append({"type":"entities","title":f"{entry.title} — Temperature protection" if len(entries)>1 else "Temperature protection",
                                   "show_header_toggle":False,"entities":temperature_rows})
        series = [(e, label) for e, label in ((indoor, "Room temperature"),
                  (target, "Heating recommendation"), (cool, "Cooling recommendation")) if available(e)]
        if series:
            chart = {"type":"history-graph","title":("Home climate" if z.options.get("equipment_mode") == "combined" else entry.title)+" — temperature","hours_to_show":24,
                     "entities":[e if legacy else row(e, label) for e, label in series]}
            if not legacy:
                chart.update(expand_legend=True, grid_options={"columns": "full", "rows": 6})
            if not (legacy or previous or prior_127):
                chart={"type":"custom:thermal-rhythm-history-card","native":chart,
                       "series":{key:e for key,e in (("room",indoor),("heat",target),("cool",cool)) if available(e)},
                       "status":status,"incident":incident,"equipment":eq,
                       "appliances":list(dict.fromkeys(e for e in scoped if e and e.startswith("climate."))),
                       "grid_options":{"columns":"full","rows":"auto"}}
            history.append(chart)
    if not legacy and (previous or prior_127) and history:
        history.insert(0, {"type":"markdown", "content":"Last 24 hours. Gaps mean history is unavailable; they do not mean the temperature was zero."})
    overview_view = {"title": "Overview", "path": "overview"}
    if legacy:
        overview_view["icon"] = "mdi:thermometer-auto"
        overview_view["cards"] = overview
    else:
        overview_view.update(type="sections", max_columns=2, sections=[
            _section([card for card in overview[2:] if card["type"]=="custom:thermal-rhythm-household-card"]),
            _section([overview[1]]+[card for card in overview[2:] if card["type"]!="custom:thermal-rhythm-household-card"]+[overview[0]]),
            _section([{"type": "custom:thermal-rhythm-schedule-card", "grid_options": {"columns": "full"}}], 2),
        ])
    if not (legacy or previous or prior_127 or prior_131):
        # Keep pre-1.3.2 specs reproducible for exact-match migration.
        overview[1].update(type="custom:thermal-rhythm-summary-card", devices=[
            card["entity"] for card in equipment if card.get("entity")
        ])
        overview_view["sections"][1]["cards"] = [overview[1]]
        for card in health:
            if card["type"] == "entities":
                card.update(type="custom:thermal-rhythm-summary-card", checks=True,
                            title=card["title"].removesuffix("Temperature protection") + "Temperature checks")
        equipment[0] = {"type":"custom:thermal-rhythm-summary-card", "intro":True}
    return {"title":"Climate Control","views":[
        overview_view,
        _detail_view("History", "mdi:chart-line", history, "No temperature history yet.", legacy),
        _detail_view("Health", "mdi:shield-check", health, "No loaded zone health entities.", legacy),
        {"title":"Equipment","path":"equipment",**({"icon":"mdi:devices"} if legacy else {}),"cards":thermostats+equipment},
        {"title":"Configuration","path":"configuration",**({"icon":"mdi:cog"} if legacy else {}),"type":"panel",
         "cards":[{"type":"custom:thermal-rhythm-admin-card"}]}]}


def _detail_view(title, icon, cards, empty, legacy):
    cards = cards or [{"type": "markdown", "content": empty}]
    view = {"title": title, "path": title.lower(), **({"icon": icon} if legacy else {})}
    if legacy:
        return {**view, "cards": cards}
    width = 2 if title == "History" else 1
    return {**view, "type": "sections", "max_columns": 2,
            "sections": [_section([card], width) for card in cards]}


def _section(cards, width=1):
    return {"type": "grid", "column_span": width, "cards": cards}
