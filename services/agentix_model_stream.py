"""Bounded thread-to-SSE bridge; billing completes independently of delivery."""
import asyncio
import json
import threading
import time
from aiohttp import web


class StreamBridge:
    def __init__(self, *, max_events=256):
        self.loop=asyncio.get_running_loop()
        self.queue=asyncio.Queue(maxsize=max_events)
        self.detached=threading.Event()
        self.overflow=False

    def publish(self, job_id, text):
        if text and not self.detached.is_set():
            self.loop.call_soon_threadsafe(self._accept,job_id,text)

    def _accept(self,job_id,text):
        if self.detached.is_set():
            return
        try:
            self.queue.put_nowait((job_id,text))
        except asyncio.QueueFull:
            self.overflow=True
            self.detached.set()

    def close(self):
        self.detached.set()


def frame(value):
    return ('data: '+json.dumps(value,ensure_ascii=False,separators=(',',':'))+'\n\n').encode('utf-8')


def chunk(job_id,model,created,delta,finish=None):
    return {'id':'chatcmpl-'+job_id,'object':'chat.completion.chunk','created':created,
            'model':model,'choices':[{'index':0,'delta':delta,'finish_reason':finish}]}


async def serve_stream(request,task,bridge,model,*,include_usage,error_reply):
    """Never cancel the worker task, including on disconnect or write failure."""
    response=None
    job_id=None
    created=int(time.time())
    async def write(data):
        await asyncio.wait_for(response.write(data),timeout=10)
    try:
        while not task.done() or not bridge.queue.empty():
            if bridge.overflow:
                raise RuntimeError('stream_delivery_overflow')
            if bridge.queue.empty():
                waiter=asyncio.create_task(bridge.queue.get())
                try:
                    done,_=await asyncio.wait({task,waiter},timeout=10,return_when=asyncio.FIRST_COMPLETED)
                    if waiter not in done:
                        if not done and response is not None:
                            await write(b': keep-alive\n\n')
                        continue
                    item=waiter.result()
                finally:
                    if not waiter.done():
                        waiter.cancel()
                        await asyncio.gather(waiter,return_exceptions=True)
            else:
                item=bridge.queue.get_nowait()
            current,text=item
            if response is None:
                job_id=current
                response=web.StreamResponse(headers={'Content-Type':'text/event-stream; charset=utf-8',
                    'Cache-Control':'no-store, no-transform','X-Accel-Buffering':'no'})
                await response.prepare(request)
                await write(frame(chunk(job_id,model,created,{'role':'assistant','content':''})))
            if current!=job_id:
                raise RuntimeError('stream_identity_mismatch')
            await write(frame(chunk(job_id,model,created,{'content':text})))
        result=await asyncio.shield(task)
        if bridge.overflow or response is None or result['id']!='chatcmpl-'+job_id:
            raise RuntimeError('stream_incomplete')
        await write(frame(chunk(job_id,model,created,{},result['choices'][0]['finish_reason'])))
        if include_usage:
            await write(frame({'id':result['id'],'object':'chat.completion.chunk','created':created,
                'model':model,'choices':[],'usage':result['usage']}))
        await write(b'data: [DONE]\n\n')
        await response.write_eof()
        return response
    except (ConnectionError, asyncio.CancelledError):
        # The task stays owned by the authority's active-task set.
        raise
    except Exception as exc:
        if response is None:
            return error_reply(exc)
        try:
            await write(frame({'error':{'message':'stream_failed','type':'agentix_api_error','code':'stream_failed'}}))
            await response.write_eof()
        except (ConnectionError,asyncio.TimeoutError):
            pass
        return response
    finally:
        bridge.close()
