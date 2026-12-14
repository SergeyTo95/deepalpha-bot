import asyncio
import json
import unittest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from services.agentix_model_stream import StreamBridge,serve_stream,frame


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_bridge_overflow_and_detach(self):
        bridge=StreamBridge(max_events=1)
        bridge.publish('job','one');bridge.publish('job','two')
        await asyncio.sleep(0)
        self.assertTrue(bridge.overflow)
        self.assertEqual(bridge.queue.get_nowait(),('job','one'))
        bridge.publish('job','three');await asyncio.sleep(0)
        self.assertTrue(bridge.queue.empty())

    async def exercise(self,mode):
        sent=asyncio.Event();release=asyncio.Event();finished=asyncio.Event()
        async def handler(request):
            bridge=StreamBridge()
            async def work():
                if mode=='early':raise ValueError('denied')
                bridge.publish('job_fixture','Привет')
                sent.set()
                await release.wait()
                if mode=='failure':raise ValueError('provider_failed')
                finished.set()
                return {'id':'chatcmpl-job_fixture','choices':[{'finish_reason':'stop'}],
                        'usage':{'prompt_tokens':2,'completion_tokens':1,'total_tokens':3}}
            task=asyncio.create_task(work())
            return await serve_stream(request,task,bridge,'velia-flash',include_usage=True,
                error_reply=lambda exc:web.json_response({'error':'denied'},status=403))
        app=web.Application();app.router.add_get('/',handler)
        async with TestClient(TestServer(app)) as client:
            if mode=='early':
                response=await client.get('/');self.assertEqual(response.status,403);return
            try:
                response=await asyncio.wait_for(client.get('/'),2)
                self.assertEqual(response.status,200)
                first=await asyncio.wait_for(response.content.readline(),2)
                self.assertIn(b'chat.completion.chunk',first)
                self.assertFalse(finished.is_set())
                self.assertEqual(await response.content.readline(),b'\n')
                second=await asyncio.wait_for(response.content.readline(),2)
                self.assertEqual(json.loads(second[6:])['choices'][0]['delta']['content'],'Привет')
                self.assertFalse(finished.is_set())
            finally:
                release.set()
            tail=await asyncio.wait_for(response.read(),2)
            if mode=='failure':
                self.assertIn(b'stream_failed',tail);self.assertNotIn(b'[DONE]',tail)
            else:
                self.assertTrue(finished.is_set());self.assertIn(b'"total_tokens":3',tail);self.assertIn(b'[DONE]',tail)

    async def test_incremental_and_final_usage(self):await self.exercise('success')
    async def test_failure_after_partial_has_no_done(self):await self.exercise('failure')
    async def test_error_before_stream_keeps_http_status(self):await self.exercise('early')

    async def test_disconnected_client_does_not_cancel_worker(self):
        release=asyncio.Event();settled=asyncio.Event();workers=[]
        async def handler(request):
            bridge=StreamBridge()
            async def work():
                bridge.publish('job_fixture','first')
                await release.wait()
                bridge.publish('job_fixture','last')
                settled.set()
                return {'id':'chatcmpl-job_fixture','choices':[{'finish_reason':'stop'}],
                        'usage':{'prompt_tokens':2,'completion_tokens':2,'total_tokens':4}}
            task=asyncio.create_task(work());workers.append(task)
            try:
                return await serve_stream(request,task,bridge,'velia-flash',include_usage=True,
                    error_reply=lambda exc:web.json_response({'error':'failed'},status=503))
            except ConnectionError:
                return web.Response(status=503)
        app=web.Application();app.router.add_get('/',handler)
        async with TestClient(TestServer(app)) as client:
            response=await asyncio.wait_for(client.get('/'),2)
            await asyncio.wait_for(response.content.readline(),2)
            response.close()
            release.set()
            await asyncio.wait_for(settled.wait(),2)
            result=await asyncio.wait_for(asyncio.shield(workers[0]),2)
            self.assertEqual(result['usage']['total_tokens'],4)
            self.assertFalse(workers[0].cancelled())

    async def test_frame_escapes_newline(self):
        raw=frame({'text':'one\ntwo'})
        self.assertEqual(raw.count(b'\n'),2)
        self.assertEqual(json.loads(raw[6:])['text'],'one\ntwo')

if __name__=='__main__':unittest.main()
