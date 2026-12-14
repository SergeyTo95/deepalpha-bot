import unittest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from agentix.financial_control_routes import setup_financial_control_routes


class Control:
    enabled=True
    calls=0
    def report(self):
        self.calls+=1
        return {'payouts_enabled':False}


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.control=Control()
        app=web.Application()
        async def authorize(request): return request.headers.get('X-Test-Operator')=='fixture'
        setup_financial_control_routes(app,control=self.control,authorize_operator=authorize)
        self.client=TestClient(TestServer(app)); await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_forbidden(self):
        response=await self.client.get('/internal/agentix/finance/report')
        self.assertEqual(response.status,403); self.assertEqual(self.control.calls,0)

    async def test_read_only_authorized(self):
        path='/internal/agentix/finance/report'; headers={'X-Test-Operator':'fixture'}
        response=await self.client.get(path,headers=headers)
        self.assertEqual(response.status,200); self.assertEqual(response.headers['Cache-Control'],'no-store')
        self.assertFalse((await response.json())['report']['payouts_enabled'])
        self.assertEqual((await self.client.post(path,headers=headers)).status,405)

    async def test_disabled(self):
        self.control.enabled=False
        response=await self.client.get('/internal/agentix/finance/report',headers={'X-Test-Operator':'fixture'})
        self.assertEqual(response.status,503); self.assertEqual(self.control.calls,0)

if __name__=='__main__': unittest.main()
