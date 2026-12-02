"""Recipient-specific notification routing; configured destinations remain authoritative."""
LEVELS=("off","critical","warning","advisory")
KEYS=tuple("incident_recipient_"+level for level in LEVELS)

def preferences(options):
    """Return overrides, rejecting ambiguous or unselected destination keys."""
    selected={"mobile:"+s for s in options.get("incident_mobile_services",[]) if isinstance(s,str)}
    selected.update("telegram:"+s for s in options.get("incident_telegram_entities",[]) if isinstance(s,str))
    result={}
    for level,key in zip(LEVELS,KEYS):
        values=options.get(key,[])
        if not isinstance(values,list) or len(values)>20:
            raise ValueError("Invalid recipient preferences")
        for value in values:
            if not isinstance(value,str) or value not in selected or value in result:
                raise ValueError("Each selected recipient may have one preference")
            result[value]=level
    return result
