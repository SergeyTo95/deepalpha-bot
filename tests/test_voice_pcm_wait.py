import asyncio
import ast
import unittest
from pathlib import Path

source=Path(__file__).resolve().parents[1] / 'desktop' / 'voice_lab_routes.py'
parsed=ast.parse(source.read_text())
method=next(node for node in parsed.body if isinstance(node,ast.AsyncFunctionDef) and node.name=='wait_for_pcm')
namespace={'asyncio':asyncio}
exec(compile(ast.Module(body=[method],type_ignores=[]),str(source),'exec'),namespace)
wait_for_pcm=namespace['wait_for_pcm']

class PCMWaitTests(unittest.IsolatedAsyncioTestCase):
    def job(self,pcm=b''):
        return {'pcm':bytearray(pcm),'state':'running','pcm_changed':asyncio.Event()}

    async def test_prebuffered_aligned_data_does_not_yield(self):
        job=self.job(bytes(24000))
        await wait_for_pcm(job,0,24000,timeout=0)
        await wait_for_pcm(job,23998,2,timeout=0)

    async def test_two_waiters_threshold_and_terminal_state(self):
        job=self.job()
        ws=asyncio.create_task(wait_for_pcm(job,0,2))
        http=asyncio.create_task(wait_for_pcm(job,0,24000))
        await asyncio.sleep(0)
        job['pcm'].extend(b'a')
        job['pcm_changed'].set()
        await asyncio.sleep(0)
        self.assertFalse(ws.done())
        self.assertFalse(http.done())
        job['pcm'].extend(b'b')
        job['pcm_changed'].set()
        await asyncio.wait_for(ws,1)
        self.assertFalse(http.done())
        job['state']='done'
        job['pcm_changed'].set()
        await asyncio.wait_for(http,1)

    async def test_fallback_wait_is_bounded(self):
        with self.assertRaises(TimeoutError):
            await wait_for_pcm(self.job(),0,2,timeout=.01)

if __name__=='__main__':
    unittest.main()

