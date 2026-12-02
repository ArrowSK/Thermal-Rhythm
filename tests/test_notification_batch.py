import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock
from custom_components.thermal_rhythm.notification_batch import NotificationBatcher

class BatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_same_destination_combines_and_preserves_every_zone(self):
        tasks=[]
        def start(coro):
            task=asyncio.create_task(coro)
            tasks.append(task)
            return task
        b=NotificationBatcher(SimpleNamespace(async_create_task=start),delay=0)
        send=AsyncMock(return_value="submitted")
        group=("mobile:mobile_app_test","mobile_app_test","alert","warning","power_unknown")
        result=await asyncio.gather(
            b.submit(group,"a","Warning","Bedroom: power unknown","a",lambda:True,send),
            b.submit(group,"b","Warning","Hall: power unknown","b",lambda:True,send))
        self.assertEqual(result,["submitted","submitted"])
        send.assert_awaited_once()
        self.assertIn("Bedroom",send.await_args.args[1])
        self.assertIn("Hall",send.await_args.args[1])
        await asyncio.gather(*tasks)
        self.assertFalse(b.pending)

    async def test_destinations_and_reasons_remain_separate_and_stale_skipped(self):
        b=NotificationBatcher(SimpleNamespace(async_create_task=asyncio.create_task),delay=0)
        send=AsyncMock(return_value="failed_or_uncertain")
        result=await asyncio.gather(
            b.submit(("one","warning"),"a","Warning","A","a",lambda:True,send),
            b.submit(("two","warning"),"b","Warning","B","b",lambda:True,send),
            b.submit(("one","warning"),"c","Warning","C","c",lambda:False,send))
        self.assertEqual(result,["failed_or_uncertain","failed_or_uncertain","destination_changed"])
        self.assertEqual(send.await_count,2)
        self.assertNotIn("C",[c.args[1] for c in send.await_args_list])
