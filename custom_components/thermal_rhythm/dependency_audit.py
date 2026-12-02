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
    for domain,lookup in (("automation","automations_with_entity"),("script","scripts_with_entity")):
        try:
            from importlib import import_module
            module=import_module("homeassistant.components."+domain)
            fn=getattr(module,lookup)
            for entity in targets:
                for ref in fn(hass,entity):
                    found.add((entity,str(ref)))
        except (ImportError,AttributeError,TypeError,RuntimeError,KeyError):
            missing.append(domain)
    return {"references":[{"entity_id":e,"consumer":r} for e,r in sorted(found)],
            "unavailable_indexes":missing,"complete":False}
