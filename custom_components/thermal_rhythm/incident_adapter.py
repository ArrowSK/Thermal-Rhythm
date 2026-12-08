"""One asynchronous, coalescing incident worker per zone; no actuator commands."""
import asyncio
import logging
from datetime import time
from homeassistant.components import persistent_notification
from homeassistant.helpers.storage import Store
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from .incidents import Incident,assess,describe_incident,RANK
from .heating import in_period
from .notification_preferences import preferences
from .notification_batch import batcher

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
                self.incident.candidate=""
                self.incident.candidate_reason=""
                self.incident.candidate_since=None
                self.incident.clear_since=None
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
        try:
            overrides=preferences(self.o)
        except ValueError:
            self.delivery_status["preferences"]="invalid_preferences"
            return result
        self.delivery_status.pop("preferences",None)
        for service in dict.fromkeys(self.o["incident_mobile_services"][:10]):
            if isinstance(service,str) and service.startswith("mobile_app_") and self.hass.services.has_service("notify",service):
                result.append(("mobile:"+service,overrides.get("mobile:"+service,self.o["incident_mobile_minimum"]),service))
            elif isinstance(service,str):
                self.delivery_status["mobile:"+service]="destination_unavailable"
        for entity in dict.fromkeys(self.o["incident_telegram_entities"][:10]):
            if not isinstance(entity,str) or not entity.startswith("notify."):
                continue
            entry=er.async_get(self.hass).async_get(entity)
            if entry is not None and entry.platform=="telegram_bot":
                result.append(("telegram:"+entity,overrides.get("telegram:"+entity,self.o["incident_telegram_minimum"]),entity))
            else:
                self.delivery_status["telegram:"+entity]="destination_unavailable"
        return result

    def quiet(self,now):
        try:
            return self.o["incident_quiet"] and in_period(now.time(),time.fromisoformat(self.o["incident_quiet_start"]),time.fromisoformat(self.o["incident_quiet_end"]))
        except (ValueError,TypeError):
            return True

    def delivery_summary(self):
        """Do not disclose destination identifiers in the household summary."""
        if not self.o["incident_mobile_services"] and not self.o["incident_telegram_entities"]:
            return "not_configured"
        if not self.storage_ok:
            return "storage_unavailable"
        values=set(self.delivery_status.values())
        if values & {"failed_or_uncertain","destination_unavailable","invalid_preferences","destination_changed"}:
            return "attention"
        if "submitted" in values:
            return "submitted_unconfirmed"
        return "not_attempted"

    def delivery_explanation(self):
        return {"not_configured":"No remote notification destinations selected.",
                "storage_unavailable":"Notification storage unavailable; remote alerts may be paused.",
                "attention":"A notification destination or recent delivery needs attention. Check delivery details.",
                "submitted_unconfirmed":"Last recorded notification submission succeeded; receipt is not confirmed.",
                "not_attempted":"No notification submission recorded in this session."}[self.delivery_summary()]

    def details(self):
        i=self.incident
        return {"incident_id":i.id or None,"severity":i.severity,"reason":i.reason,
            "summary":describe_incident(i.reason),"notification_status":self.delivery_summary(),
            "notification_summary":self.delivery_explanation(),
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
            try:
                listener()
            except Exception:
                _LOGGER.exception("Thermal Rhythm incident listener failed")

    def local(self):
        i=self.incident
        key=(i.id,i.severity,i.reason)
        if key==self.local_key:
            return
        self.local_key=key
        nid="thermal_rhythm_incident_"+self.z.entry.entry_id
        if i.severity=="normal":
            persistent_notification.async_dismiss(self.hass,nid)
        elif RANK[i.severity]>=2 and (self.o["resilience_notifications"] or self.o["temperature_notifications"] or self.o["pet_guard"] or self.o.get("frost_always_enabled")):
            persistent_notification.async_create(self.hass,
                f"{self.z.entry.title}: {describe_incident(i.reason)}. Check the Climate Control dashboard.",
                title="Thermal Rhythm — "+i.severity,notification_id=nid)

    async def send(self,key,target,kind,monitor,attrs=None):
        i=self.incident
        title="Thermal Rhythm — "+("recovered" if kind=="recovery" else i.severity)
        reason=describe_incident(i.reason)
        temp=f" Indoor {monitor.temperature_c:.1f} °C." if monitor.temperature_c is not None else " Indoor temperature unknown."
        msg=f"{self.z.entry.title}: {reason}.{temp} Check Climate Control for current equipment status."
        if self.o["pet_guard"]:
            msg+=f" Protected range {self.o['protected_min_c']}–{self.o['protected_max_c']} °C."
        if attrs and kind not in ("recovery","digest","test"):
            if i.reason.startswith("primary_restart_") and attrs.get("restart_wait_detail"):
                msg+=" Recovery detail: "+str(attrs["restart_wait_detail"])+"."
            inactive=attrs.get("incident_inactive_backup") if i.severity not in ("critical","emergency") else None
            faults=[f"{role.replace('_',' ')}: {v.get('reason','unknown').replace('_',' ')}" for role,v in attrs.get("equipment_health",{}).items() if role!=inactive and v.get("state") in ("failed","suspect")]
            if faults:
                msg+=" Equipment: "+"; ".join(faults[:4])+"."
            power=attrs.get("power_status")
            if power not in (None,"not_configured","power_ready"):
                msg+=" Mains: "+power.replace("_"," ")+"."
            phase=attrs.get("failover_phase")
            if phase not in (None,"normal"):
                if phase!=i.reason:
                    msg+=" Backup: "+describe_incident(phase)+"."
            if attrs.get("hvac_decision_reason") in ("protection_unserved_low","protection_unserved_high"):
                msg+=" The required heating or cooling role is unavailable or restricted by the current policy. Check season and equipment settings."
            if i.severity=="critical":
                msg+=" Verify equipment and arrange local assistance if remote recovery is unavailable."
        if kind=="test":
            title="Thermal Rhythm — notification test"
            msg="This is a test of the selected notification channel. No equipment command was issued."
        if kind=="digest":
            title="Thermal Rhythm — daily summary"
            msg=f"{self.z.entry.title}: {i.severity}, {reason}.{temp}"
        tag="thermal_rhythm_"+self.z.entry.entry_id+("_"+kind if kind in ("digest","test") else "")
        def valid():
            return (not self.z.closed and self.z.configuration_current
                and any(k==key and t==target and minimum!="off" for k,minimum,t in self.routes()))
        if not valid():
            self.delivery_status[key]="destination_changed"
            return
        async def deliver(title,message,tag):
            return await self.deliver(key,target,title,message,tag)
        if self.o["incident_group_related"] and (kind=="digest" or
                kind in ("alert","reminder") and i.severity in ("advisory","warning")):
            group=(key,target,kind,"daily" if kind=="digest" else i.severity,
                   "summary" if kind=="digest" else i.reason)
            result=await batcher(self.hass).submit(group,self.z.entry.entry_id,title,msg,tag,valid,deliver)
        else:
            result=await deliver(title,msg,tag)
        self.delivery_status[key]=result

    async def deliver(self,key,target,title,msg,tag):
        """One transport attempt; callers already recorded persistent delivery state."""
        try:
            async with asyncio.timeout(15):
                if key.startswith("mobile:"):
                    await self.hass.services.async_call("notify",target,{"title":title,"message":msg,
                        "data":{"tag":tag,
                            "group":"thermal_rhythm","url":"/thermal-rhythm-climate/overview","clickAction":"/thermal-rhythm-climate/overview"}},blocking=True)
                else:
                    await self.hass.services.async_call("notify","send_message",{"entity_id":target,"title":title,"message":msg},blocking=True)
            return "submitted"
        except asyncio.CancelledError:
            raise
        except Exception:
            _LOGGER.warning("Thermal Rhythm notification delivery failed or uncertain (%s)",key.split(":")[0])
            return "failed_or_uncertain"

    async def send_batch(self,batch,monitor,attrs=None):
        semaphore=asyncio.Semaphore(5)
        async def send_one(key,target,kind):
            async with semaphore:
                if not self.z.closed:
                    await self.send(key,target,kind,monitor,attrs)
        await asyncio.gather(*(send_one(*item) for item in batch))

    async def test(self):
        async with self.lock:
            now=dt_util.utcnow().timestamp()
            if now-self.last_test<60:
                raise ValueError("Wait 60 seconds between tests.")
            routes=[(k,t) for k,m,t in self.routes() if m!="off"]
            if not routes:
                raise ValueError("No enabled notification destinations.")
            self.last_test=now
            await self.send_batch([(k,t,"test") for k,t in routes],self.z.monitor)
            submitted=sum(self.delivery_status.get(k)=="submitted" for k,t in routes)
            failed=len(routes)-submitted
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
                    # Candidate timing must not run through an HA outage. Start a new confirmation after loading.
                    # Close routine recovery warnings once normal control and
                    # monitoring actually return; genuine faults retain clearance timing.
                    routine_recovered=(severity=="normal" and monitor.status=="normal"
                        and self.z.active_guard.armed and self.z.dispatch_permitted
                        and self.incident.severity=="warning"
                        and (self.incident.reason.startswith("primary_restart_waiting_for_")
                             or self.incident.reason in ("primary_restart_checkpoint_changed","primary_restart_heater_unavailable","primary_heat_only_recovery")))
                    self.incident.update(now,severity,reason,delay,0 if routine_recovered else self.o["incident_recovery_seconds"])
                    try:
                        self.local()
                    except Exception:
                        _LOGGER.exception("Thermal Rhythm local incident notification failed")
                    saved=await self.persist()
                    if saved:
                        batch=[]
                        for key,minimum,target in self.routes():
                            kind=self.incident.due(key,now,minimum,self.quiet(local),self.o["incident_recovery"])
                            if not kind:
                                continue
                            self.incident.record(key,now,kind)
                            batch.append((key,target,kind))
                        # Persist all attempts before dispatch; no blind retries. Concurrent bounded send.
                        if batch and await self.persist():
                            await self.send_batch(batch,monitor,attrs)
                        day=local.date().isoformat()
                        if self.o["incident_digest"] and local.hour==8 and self.last_digest!=day and not self.quiet(local):
                            self.last_digest=day
                            if await self.persist():
                                await self.send_batch([(k,t,"digest") for k,m,t in self.routes() if m!="off"],monitor)
                    if self.incident.recovery and saved and (not self.quiet(local) or not self.o["incident_recovery"]):
                        self.history.append({"id":self.incident.id,"opened":self.incident.opened,"resolved":now,"peak":self.incident.peak_severity,"reason":self.incident.last_reason})
                        self.history=self.history[-20:]
                        self.incident.reset()
                        await self.persist()
                    self.publish()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    _LOGGER.exception("Thermal Rhythm incident processing failed")
