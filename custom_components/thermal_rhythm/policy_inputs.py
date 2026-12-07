"""Read existing HA inputs without introducing mandatory helpers."""
from homeassistant.const import UnitOfTemperature
from homeassistant.util.unit_conversion import TemperatureConverter
from .advanced import DelayedState, aggregate, select_schedule, proximity_home
from .engine import finite_number

class PolicyInputs:
    def __init__(self,zone):
        self.z=zone
        self.o=zone.options
        self.presence=DelayedState()
        self.room=DelayedState()
        self.window=DelayedState()
        self.proximity=DelayedState()
        self.towards=DelayedState()
        self.absent_since=None
        self.household_home=True
        self.room_home=None
        self.room_gate=True
        self.presence_waits=[]

    def state(self,key):
        return self.z.hass.states.get(self.o.get(key)) if self.o.get(key) else None

    def boolean(self,entity):
        value=self.z._state(entity)
        return {"on":True,"active":True,"off":False,"idle":False,"paused":False}.get(value)

    def calibration_allowed(self):
        entity=self.o.get("calibration_enable_entity")
        return not entity or self.boolean(entity) is True

    def temperature(self,key,default):
        state=self.state(key)
        if not self.o.get(key):
            return default
        if state is None:
            return None
        value=finite_number(state.state)
        unit=state.attributes.get("unit_of_measurement")
        # HA input_number helpers can be configured with the common ASCII unit
        # spellings. Accept only unambiguous units; never assume a missing unit.
        unit={"C":UnitOfTemperature.CELSIUS,"F":UnitOfTemperature.FAHRENHEIT}.get(unit,unit)
        if value is None or unit not in (UnitOfTemperature.CELSIUS,UnitOfTemperature.FAHRENHEIT,UnitOfTemperature.KELVIN):
            return None
        return TemperatureConverter.convert(value,unit,UnitOfTemperature.CELSIUS)

    def comfort_eco(self):
        c=self.temperature("comfort_temperature_entity",self.o["reference_temperature_c"])
        e=self.temperature("eco_temperature_entity",self.o["eco_temperature_c"])
        if self.o["dynamic_fallback"]:
            if c is None:
                c=self.temperature("comfort_fallback_entity",self.o["reference_temperature_c"])
            if e is None:
                e=self.temperature("eco_fallback_entity",self.o["eco_temperature_c"])
        return c,e

    def schedule(self):
        ids=self.o["schedule_entities"]
        if not ids:
            return None
        states={e:self.z._state(e) for e in ids}
        names={e:getattr(self.z.hass.states.get(e),"name",e) for e in ids}
        choice=self.z._state(self.o["schedule_selector_entity"]) if self.o.get("schedule_selector_entity") else None
        return select_schedule(ids,states,names,choice)

    def evaluate(self,now,windows):
        o=self.o
        people=[True if self.z._state(e)=="home" else None if self.z._state(e) in ("unknown","unavailable","") else False for e in o["presence_entities"]]
        if o.get("guest_entity"):
            people.append(self.boolean(o["guest_entity"]))
        pairs=(("proximity_distance_entity","proximity_direction_entity"),
               ("proximity_second_distance_entity","proximity_second_direction_entity"))
        selected=[(distance_key,direction_key) for distance_key,direction_key in pairs
                  if o.get(distance_key) or o.get(direction_key)]
        proximity_configured=bool(selected)
        near_values=[]
        towards_values=[]
        for distance_key,direction_key in selected:
            s=self.state(distance_key)
            d=self.state(direction_key)
            distance=finite_number(s.state) if s else None
            unit=s.attributes.get("unit_of_measurement") if s else None
            factor={"m":0.001,"km":1,"mi":1.609344,"ft":0.0003048}.get(unit)
            direction=d.state if d else None
            near=proximity_home(distance*factor if distance is not None and factor else None,direction,o["proximity_distance_km"])
            near_values.append(near)
            towards_values.append(None if near is None else bool(near and direction=="towards"))
        approaching=self.proximity.update(aggregate(near_values),now,o["proximity_seconds"],o["proximity_off_seconds"]) if selected else None
        on_way=self.towards.update(aggregate(towards_values),now,o["proximity_seconds"],o["proximity_off_seconds"]) if selected else None
        # Arrival and approaching are independently delayed. Applying the
        # arrival delay again to a confirmed approach compounds the two waits.
        person_home=self.presence.update(aggregate(people),now,o["presence_on_seconds"],o["presence_off_seconds"]) if people else False if proximity_configured else True
        home=aggregate([person_home,approaching]) if proximity_configured else person_home
        self.household_home=home
        self.presence_waits=[]
        def pending(label,tracker,on,off):
            seconds=tracker.initializing_seconds(now,on,off)
            if seconds is not None:
                self.presence_waits.append({"input":label,"seconds":int(seconds+0.999999)})
        if home is None:
            if people:
                pending("Household presence",self.presence,o["presence_on_seconds"],o["presence_off_seconds"])
            if selected:
                pending("Proximity",self.proximity,o["proximity_seconds"],o["proximity_off_seconds"])
        self.room_home=None
        self.room_gate=True
        if o["room_presence_entities"]:
            room=self.room.update(aggregate([self.boolean(e) for e in o["room_presence_entities"]]),now,o["room_on_seconds"],o["room_off_seconds"])
            if o.get("room_presence_schedule"):
                gate=self.boolean(o["room_presence_schedule"])
                self.room_gate=gate
                room=room if gate is True else False if gate is False else None
            self.room_home=room
            if home is True:
                # A confirmed journey towards home can preheat an empty room;
                # a stationary arrived device does not bypass room presence.
                home=True if on_way is True else room
                if home is None:
                    pending("Room presence",self.room,o["room_on_seconds"],o["room_off_seconds"])
        if home is not None:
            self.presence_waits=[]
        if home is False:
            if self.absent_since is None:
                self.absent_since=now
        else:
            self.absent_since=None
        if windows:
            raw=None if any(v not in ("on","off") for v in windows) else "on" in windows
            # An unknown physical sensor cannot be masked by a closed reading.
            win=self.window.update(raw,now,o["window_on_seconds"],o["window_off_seconds"])
            window_states=("on" if win is True else "off" if win is False else "unknown",)
        else:
            window_states=()
        party=aggregate([self.boolean(e) for e in o["party_entities"]])
        forced_eco=aggregate([self.boolean(e) for e in o["force_eco_entities"]])
        return home,window_states,party,forced_eco
