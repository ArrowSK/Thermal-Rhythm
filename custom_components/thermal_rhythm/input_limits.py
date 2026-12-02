"""Bound untrusted configuration documents before use; no HA or network I/O."""
import json

MAX_DEPTH=24
MAX_NODES=4096

def _pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key]=value
    return result

def _constant(value):
    raise ValueError("nonfinite JSON constant")

def check_structure(value):
    pending=[(value,0)]
    count=0
    while pending:
        node,depth=pending.pop()
        count+=1
        if depth>MAX_DEPTH or count>MAX_NODES:
            raise ValueError("configuration structure too complex")
        if isinstance(node,dict):
            if len(node)>MAX_NODES or any(not isinstance(k,str) for k in node):
                raise ValueError("invalid configuration mapping")
            pending.extend((child,depth+1) for child in node.values())
        elif isinstance(node,(list,tuple)):
            if len(node)>MAX_NODES:
                raise ValueError("configuration structure too complex")
            pending.extend((child,depth+1) for child in node)
        if len(pending)+count>MAX_NODES:
            raise ValueError("configuration structure too complex")

def strict_json(text):
    # Preflight nesting before the recursive decoder. Respect quoted strings
    # and escaped quotes; malformed JSON still belongs to the decoder.
    depth=0
    quoted=False
    escaped=False
    for char in text:
        if quoted:
            if escaped:
                escaped=False
            elif char=="\\":
                escaped=True
            elif char=='"':
                quoted=False
        elif char=='"':
            quoted=True
        elif char in "[{":
            depth+=1
            if depth>MAX_DEPTH:
                raise ValueError("configuration nesting too deep")
        elif char in "]}":
            depth=max(0,depth-1)
    try:
        result=json.loads(text,object_pairs_hook=_pairs,parse_constant=_constant)
    except RecursionError as err:
        raise ValueError("configuration nesting too deep") from err
    check_structure(result)
    return result
