import hashlib
import unittest
from types import SimpleNamespace
from agentix.economy_draft import ALPHABET, USDT_MAINNET
from services.payments.tron_checkout_gate import worker_ready


class Cursor:
    def __init__(self, row=None):
        self.row=row
        self.query=None

    def execute(self, query):
        self.query=query

    def fetchone(self):
        return self.row


def synthetic_address():
    raw=b'\x41'+b'\x07'*20
    raw+=hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    number=int.from_bytes(raw,'big'); result=''
    while number:
        number,digit=divmod(number,58); result=ALPHABET[digit]+result
    return result


class GateTests(unittest.TestCase):
    def setUp(self):
        self.config=SimpleNamespace(configured=True,deposit_address=synthetic_address())
        self.env={'VELIA_TRON_RELEASE_QUALIFIED':'true'}

    def test_default_off(self):
        cur=Cursor((1,))
        self.assertFalse(worker_ready(cur,self.config,env={}))
        self.assertIsNone(cur.query)

    def test_bad_configuration(self):
        for address in ('invalid',USDT_MAINNET):
            cur=Cursor((1,)); self.config.deposit_address=address
            self.assertFalse(worker_ready(cur,self.config,env=self.env))
            self.assertIsNone(cur.query)

    def test_no_recent_worker(self):
        cur=Cursor()
        self.assertFalse(worker_ready(cur,self.config,env=self.env))
        self.assertIn("last_success_at >= NOW() - INTERVAL '120 seconds'",cur.query)
        self.assertIn('last_error_code IS NULL',cur.query)

    def test_qualified_config_with_heartbeat(self):
        self.assertTrue(worker_ready(Cursor((1,)),self.config,env=self.env))


if __name__=='__main__': unittest.main()
