"""One asynchronous, coalescing incident worker per zone; no actuator commands."""
import asyncio
import logging
from datetime import time
from homeassistant.components import persistent_notification
from homeassistant.helpers.storage import Store
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from .incidents import Incident,assess,RANK
from .heating import in_period

_LOGGER=logging.getLogger(__name__)

class IncidentAdapter:
    def __init__(self,zone):
        self.z=zone
        self.o=zone.options
        self.hass=zone.hass
        self.incident=Incident()
        self.store=None
        self.storage_ok=False
        self.saved=None
        self.task=None
        self.latest=None
        self.lock=asyncio.Lock()
        self.local_key=None
        self.delivery_status={}
        self.last_digest=""
        self.history=[]
        self.last_test=0

    async def load(self):
        try:
            self.store=Store(self.hass,1,"thermal_rhythm.incidents."+self.z.entry.entry_id)
            value=await self.store.async_load()
            if isinstance(value,dict):
                self.incident=Incident.load(value.get("incident"))
                self.last_digest=value.get("last_digest","")
                self.history=value.get("history",[]) if isinstance(value.get("history",[]),list) else []
                self.history=self.history[-20:]
            self.storage_ok=True
            # Retire legacy duplicate local alerts on migration.
            for key in ("thermal_rhythm_","thermal_rhythm_health_"):
                persistent_notification.async_dismiss(self.hass,key+self.z.entry.entry_id)
        except Exception:
            self.storage_ok=False
            _LOGGER.exception("Thermal Rhythm incident storage unavailable; remote alerts paused")

    async def persist(self):
        value={"incident":self.incident.dump(),"last_digest":self.last_digest,"history":list(self.history)}
        if value==self.saved:
            return self.storage_ok
        try:
            if self.store is None:
                return False
            await self.store.async_save(value)
            self.saved=value
            self.storage_ok=True
            return True
        except Exception:
            self.storage_ok=False
            _LOGGER.exception("Thermal Rhythm incident state could not be saved")
            return False

    def submit(self,attrs,monitor):
        self.latest=(dict(attrs),monitor)
        if self.task is None or self.task.done():
            self.task=self.hass.async_create_task(self.run())

    def stop(self):
        if self.task and not self.task.done():
            self.task.cancel()

    def routes(self):
        result=[]
        for service in self.o["incident_mobile_services"][:10]:
            if isinstance(service,str) and service.startswith("mobile_app_") and self.hass.services.has_service("notify",service):
                result.append(("mobile:"+service,self.o["incident_mobile_minimum"],service))
        for entity in self.o["incident_telegram_entities"][:10]:
            if not isinstance(entity,str) or not entity.startswith("notify."):
                continue
            entry=er.async_get(self.hass).async_get(entity)
            if entry is not None and entry.platform=="telegram_bot":
                result.append(("telegram:"+entity,self.o["incident_telegram_minimum"],entity))
        return result

    def quiet(self,now):
        try:
            return self.o["incident_quiet"] and in_period(now.time(),time.fromisoformat(self.o["incident_quiet_start"]),time.fromisoformat(self.o["incident_quiet_end"]))
        except (ValueError,TypeError):
            return True

    def details(self):
        i=self.incident
        return {"incident_id":i.id or None,"severity":i.severity,"reason":i.reason,
            "opened":i.opened or None,"acknowledged":i.severity!="normal" and i.acknowledged>=RANK[i.severity],
            "snooze_until":i.snooze_until,"storage_ok":self.storage_ok,"delivery_status":dict(self.delivery_status),"recent_resolved":list(self.history)}

    async def action(self,action):
        async with self.lock:
            if action=="ack":
                self.incident.acknowledge()
            elif action=="snooze":
                self.incident.snooze(dt_util.utcnow().timestamp())
            await self.persist()
            self.publish()

    def publish(self):
        # Do not request a control evaluation from the notification worker.
        for listener in tuple(self.z.listeners):
            listener()

    def local(self):
        i=self.incident
        key=(i.id,i.severity,i.reason)
        if key==self.local_key:
            return
        self.local_key=key
        nid="thermal_rhythm_incident_"+self.z.entry.entry_id
        if i.severity=="normal":
            persistent_notification.async_dismiss(self.hass,nid)
        elif RANK[i.severity]>=2 and (self.o["resilience_notifications"] or self.o["temperature_notifications"] or self.o["pet_guard"]):
            persistent_notification.async_create(self.hass,
                f"{self.z.entry.title}: {i.reason.replace('_',' ')}. Check the Climate Control dashboard.",
                title="Thermal Rhythm — "+i.severity,notification_id=nid)

    async def send(self,key,target,kind,monitor):
        i=self.incident
        title="Thermal Rhythm — "+("recovered" if kind=="recovery" else i.severity)
        reason=i.reason.replace("_"," ")
        temp=f" Indoor {monitor.temperature_c:.1f} °C." if monitor.temperature_c is not None else " Indoor temperature unknown."
        msg=f"{self.z.entry.title}: {reason}.{temp} Check Climate Control for current equipment status."
        if self.o["pet_guard"]:
            msg+=f" Protected range {self.o['protected_min_c']}–{self.o['protected_max_c']} °C."
        if kind=="test":
            title="Thermal Rhythm — notification test"
            msg="This is a test of the selected notification channel. No equipment command was issued."
        if kind=="digest":
            title="Thermal Rhythm — daily summary"
            msg=f"{self.z.entry.title}: {i.severity}, {reason}.{temp}"
        try:
            async with asyncio.timeout(15):
                if key.startswith("mobile:"):
                    await self.hass.services.async_call("notify",target,{"title":title,"message":msg,
                        "data":{"tag":"thermal_rhythm_"+self.z.entry.entry_id+("_"+kind if kind in ("digest","test") else ""),
                            "group":"thermal_rhythm","url":"/thermal-rhythm-climate/overview","clickAction":"/thermal-rhythm-climate/overview"}},blocking=True)
                else:
                    await self.hass.services.async_call("notify","send_message",{"entity_id":target,"title":title,"message":msg},blocking=True)
            self.delivery_status[key]="submitted"
        except asyncio.CancelledError:
            raise
        except Exception:
            self.delivery_status[key]="failed_or_uncertain"
            _LOGGER.warning("Thermal Rhythm notification delivery failed or uncertain (%s)",key.split(":")[0])

    async def test(self):
        async with self.lock:
            now=dt_util.utcnow().timestamp()
            if now-self.last_test<60:
                raise ValueError("Wait 60 seconds between tests.")
            routes=[(k,t) for k,m,t in self.routes() if m!="off"]
            if not routes:
                raise ValueError("No enabled notification destinations.")
            self.last_test=now
            submitted=failed=0
            for key,target in routes:
                await self.send(key,target,"test",self.z.monitor)
                if self.delivery_status.get(key)=="submitted":
                    submitted+=1
                else:
                    failed+=1
            self.publish()
            return {"submitted":submitted,"failed":failed}

    async def run(self):
        while self.latest is not None and not self.z.closed:
            attrs,monitor=self.latest
            self.latest=None
            async with self.lock:
                try:
                    local=dt_util.now()
                    now=local.timestamp()
                    severity,reason,delay=assess(attrs,monitor,self.o)
                    self.incident.update(now,severity,reason,delay,self.o["incident_recovery_seconds"])
                    self.local()
                    saved=await self.persist()
                    if saved:
                        for key,minimum,target in self.routes():
                            kind=self.incident.due(key,now,minimum,self.quiet(local),self.o["incident_recovery"])
                            if not kind:
                                continue
                            # Persist before dispatch. Uncertain delivery is not blindly retried.
                            self.incident.record(key,now,kind)
                            if await self.persist():
                                await self.send(key,target,kind,monitor)
                        day=local.date().isoformat()
                        if self.o["incident_digest"] and local.hour==8 and self.last_digest!=day and not self.quiet(local):
                            self.last_digest=day
                            if await self.persist():
                                for key,minimum,target in self.routes():
                                    if minimum!="off":
                                        await self.send(key,target,"digest",monitor)
                    if self.incident.recovery and saved and (not self.quiet(local) or not self.o["incident_recovery"]):
                        self.history.append({"id":self.incident.id,"opened":self.incident.opened,"resolved":now})
                        self.history=self.history[-20:]
                        self.incident.reset()
                        await self.persist()
                    self.publish()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    _LOGGER.exception("Thermal Rhythm incident processing failed")
