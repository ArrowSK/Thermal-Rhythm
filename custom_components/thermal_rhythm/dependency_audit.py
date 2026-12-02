"""Read-only, deliberately incomplete dependency discovery."""
import re

ENTITY=re.compile(r"\b[a-z][a-z0-9_]*\.[a-z0-9_]+\b")

def scan_references(document,targets):
    """Scan parsed structures for literal entity references; never evaluate templates."""
    target=set(targets)
    result=[]
    def visit(value,path,depth):
        if depth>40:
            return
        if isinstance(value,dict):
            for key,child in value.items():
                visit(child,path+(str(key),),depth+1)
        elif isinstance(value,list):
            for index,child in enumerate(value):
                visit(child,path+(str(index),),depth+1)
        elif isinstance(value,str):
            for entity in sorted(set(ENTITY.findall(value)) & target):
                result.append({"entity_id":entity,"path":"/".join(path)})
    visit(document,(),0)
    return result

def live_dependencies(hass,targets):
    """Use HA's automation/script reference index where exposed. No configuration edits."""
    found=set()
    missing=[]
    # Resolve device/area/label targeting where registry information is present.
    scopes={e:[("entity",e)] for e in targets}
    try:
        from homeassistant.helpers import entity_registry as er, device_registry as dr
        entities=er.async_get(hass)
        devices=dr.async_get(hass)
        for entity in targets:
            entry=entities.async_get(entity)
            if entry is None:
                continue
            device=devices.async_get(entry.device_id) if entry.device_id else None
            if entry.device_id:
                scopes[entity].append(("device",entry.device_id))
            area=entry.area_id or (device.area_id if device else None)
            if area:
                scopes[entity].append(("area",area))
            labels=set(getattr(entry,"labels",()) or ()) | set(getattr(device,"labels",()) or ())
            scopes[entity].extend(("label",label) for label in labels)
    except (AttributeError,TypeError,KeyError,ImportError):
        missing.append("registry_scopes")
    # Explicit HA 2026.11 public reference functions; no dynamic name guessing.
    indexes={}
    try:
        from homeassistant.components.automation import (
            automations_with_entity,automations_with_device,automations_with_area,automations_with_label)
        indexes["automation"]={"entity":automations_with_entity,"device":automations_with_device,
            "area":automations_with_area,"label":automations_with_label}
    except ImportError:
        missing.append("automation")
    try:
        from homeassistant.components.script import (
            scripts_with_entity,scripts_with_device,scripts_with_area,scripts_with_label)
        indexes["script"]={"entity":scripts_with_entity,"device":scripts_with_device,
            "area":scripts_with_area,"label":scripts_with_label}
    except ImportError:
        missing.append("script")
    for domain,functions in indexes.items():
        for entity in targets:
            for kind,value in scopes[entity]:
                try:
                    for ref in functions[kind](hass,value):
                        found.add((entity,str(ref)))
                except (AttributeError,TypeError,RuntimeError,KeyError):
                    missing.append(domain+"_"+kind)
    return {"references":[{"entity_id":e,"consumer":r} for e,r in sorted(found)],
            "unavailable_indexes":sorted(set(missing)),"complete":False}
