"""Bounded same-destination batching; only noncritical notifications may wait."""
import asyncio
from dataclasses import dataclass
from hashlib import sha256
import logging

_LOGGER=logging.getLogger(__name__)
KEY="thermal_rhythm_notification_batcher"

@dataclass
class Delivery:
    zone: str
    title: str
    message: str
    tag: str
    valid: object
    deliver: object
    future: asyncio.Future

class NotificationBatcher:
    def __init__(self,hass,delay=2):
        self.hass=hass
        self.delay=delay
        self.pending={}

    async def submit(self,group,zone,title,message,tag,valid,deliver):
        future=asyncio.get_running_loop().create_future()
        item=Delivery(zone,title,message,tag,valid,deliver,future)
        items=self.pending.get(group)
        if items is None:
            items=[item]
            self.pending[group]=items
            self.hass.async_create_task(self.flush(group))
        else:
            items.append(item)
        return await future

    async def flush(self,group):
        items=[]
        try:
            await asyncio.sleep(self.delay)
            items=self.pending.pop(group,[])
            live=[]
            for item in items:
                if item.future.cancelled():
                    continue
                if item.valid():
                    live.append(item)
                else:
                    item.future.set_result("destination_changed")
            # Split long batches; never truncate a zone's incident message.
            while live:
                batch=[live.pop(0)]
                length=len(batch[0].message)
                while live and len(batch)<5 and length+len(live[0].message)+2<=3000:
                    item=live.pop(0)
                    batch.append(item)
                    length+=len(item.message)+2
                # A previous delivery may have awaited network I/O; check again.
                ready=[]
                for item in batch:
                    if not item.future.done():
                        if item.valid():
                            ready.append(item)
                        else:
                            item.future.set_result("destination_changed")
                if not ready:
                    continue
                first=ready[0]
                title,message,tag=first.title,first.message,first.tag
                if len(ready)>1:
                    message="\n\n".join(item.message for item in ready)
                    identity="|".join((*group, *sorted(item.zone for item in ready)))
                    tag="thermal_rhythm_group_"+sha256(identity.encode()).hexdigest()[:20]
                    title=first.title+f" ({len(ready)} rooms)"
                result=await first.deliver(title,message,tag)
                for item in ready:
                    if not item.future.done():
                        item.future.set_result(result)
        except asyncio.CancelledError:
            raise
        except Exception:
            _LOGGER.exception("Thermal Rhythm notification grouping failed")
        finally:
            # Resolve every waiter on failure; never cause a blind resend.
            if not items:
                items=self.pending.pop(group,[])
            for item in items:
                if not item.future.done():
                    item.future.set_result("failed_or_uncertain")

def batcher(hass):
    if KEY not in hass.data:
        hass.data[KEY]=NotificationBatcher(hass)
    return hass.data[KEY]
