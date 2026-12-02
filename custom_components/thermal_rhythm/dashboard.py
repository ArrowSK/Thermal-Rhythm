"""Native Lovelace configuration generator. Does not read/write dashboard storage."""
from homeassistant.helpers import entity_registry as er
from .const import DOMAIN
from .master import KEY

DASHBOARD_PATH="thermal-rhythm-climate"

def dashboard_spec(hass):
    manager=hass.data[KEY]
    master=manager.entity.entity_id
    registry=er.async_get(hass)
    overview=[{"type":"markdown","content":"Thermal Rhythm controls automatic management, not appliance power. Turning it off leaves native equipment controls in charge. Turning it on permits explicit zone rearming."},
        {"type":"entities","title":"Automatic climate management","show_header_toggle":False,"entities":[master]}]
    health=[]
    history=[]
    for entry in hass.config_entries.async_entries(DOMAIN):
        z=getattr(entry,"runtime_data",None)
        if z is None or z.closed:
            continue
        def entity(domain,suffix):
            return registry.async_get_entity_id(domain,DOMAIN,f"{entry.entry_id}_{suffix}")
        rows=[]
        for domain,suffix in (("switch","heating_control"),("sensor","recommended_temperature"),("sensor","recommended_cooling_temperature"),
                ("sensor","requested_hvac_mode"),("switch","circulation_control"),("button","resume_adaptive")):
            eid=entity(domain,suffix)
            if eid and hass.states.get(eid) is not None:
                rows.append(eid)
        for key in ("room_temperature_entity","outdoor_temperature_entity"):
            eid=z.options.get(key)
            if eid and hass.states.get(eid) is not None and eid not in rows:
                rows.append(eid)
        incident=entity("sensor","incident")
        eq=entity("sensor","equipment_health")
        if incident:
            rows.append(incident)
        if rows:
            overview.append({"type":"entities","title":entry.title,"show_header_toggle":False,"entities":rows})
        # Clearly label direct native appliance operation; it is not an integration command.
        if hass.states.get(z.source) is not None:
            overview.append({"type":"thermostat","entity":z.source,"name":entry.title+" — native thermostat"})
        ids=[e for e in (incident,eq,entity("button","incident_ack"),entity("button","incident_snooze"),
            entity("binary_sensor","temperature_low"),entity("binary_sensor","temperature_high"),
            entity("binary_sensor","temperature_fault")) if e and hass.states.get(e) is not None]
        if ids:
            health.append({"type":"entities","title":entry.title,"show_header_toggle":False,"entities":ids})
        ids=[e for e in (z.options.get("room_temperature_entity"),entity("sensor","recommended_temperature"),
            entity("sensor","recommended_cooling_temperature")) if e and hass.states.get(e) is not None]
        if ids:
            history.append({"type":"history-graph","title":entry.title+" — actual and recommended temperature","hours_to_show":24,"entities":ids})
    return {"title":"Climate Control","views":[
        {"title":"Overview","path":"overview","icon":"mdi:thermometer-auto","cards":overview},
        {"title":"Temperature history","path":"history","icon":"mdi:chart-line","cards":history or [{"type":"markdown","content":"No temperature history entities available."}]},
        {"title":"Health","path":"health","icon":"mdi:shield-check","cards":health or [{"type":"markdown","content":"No loaded zone health entities."}]}]}
