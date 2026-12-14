import json
import unittest
from services.agentix_api_metering import TariffError, quote, settle


def product(**overrides):
    return {"enabled":True,"unit_price":1,"metadata_json":json.dumps({"agentix_metering":{
        "version":1,"input_per_million":1000,"output_per_million":2000}}),**overrides}


def usage(p,c):
    return {"prompt_tokens":p,"completion_tokens":c,"total_tokens":p+c}


class MeteringTests(unittest.TestCase):
    def test_actual_charge_and_release(self):
        reserved,snapshot=quote(product(),1024)
        self.assertEqual(reserved,35)
        self.assertEqual(settle(snapshot,usage(1000,1000),reserved),(3,32))

    def test_rounding_and_minimum(self):
        reserved,snapshot=quote(product(unit_price=3),100)
        self.assertEqual(settle(snapshot,usage(1,1),reserved),(3,reserved-3))
        reserved,snapshot=quote(product(),100)
        self.assertEqual(settle(snapshot,usage(1001,1),reserved),(2,reserved-2))

    def test_price_snapshot_immutable(self):
        p=product(); reserved,snapshot=quote(p,1024)
        p["metadata_json"]=None
        self.assertEqual(settle(snapshot,usage(1000,1000),reserved),(3,32))

    def test_disabled_and_invalid_price(self):
        for p in (product(enabled=False),product(unit_price=0),product(unit_price=True),product(metadata_json=None),product(metadata_json="bad")):
            with self.subTest(p=p),self.assertRaises(TariffError):
                quote(p,1024)

    def test_usage_and_reserve_limits(self):
        reserved,snapshot=quote(product(),100)
        for u in (usage(32769,1),usage(1,101),usage(-1,1),usage(True,1),{"prompt_tokens":1,"completion_tokens":1,"total_tokens":9},usage(0,0)):
            with self.subTest(u=u),self.assertRaises(TariffError):
                settle(snapshot,u,reserved)
        with self.assertRaises(TariffError):
            settle(snapshot,usage(1,1),reserved+1)

    def test_conservation_grid(self):
        for cap in (1,100,512,1024):
            reserved,snapshot=quote(product(),cap)
            for p in (0,1,999,1000,32768):
                for c in (0,1,cap):
                    if not p+c: continue
                    charged,released=settle(snapshot,usage(p,c),reserved)
                    self.assertGreaterEqual(charged,1)
                    self.assertGreaterEqual(released,0)
                    self.assertEqual(charged+released,reserved)

    def test_reject_tampered_snapshot(self):
        reserved,snapshot=quote(product(),100)
        for change in ({"input_per_million":-1},{"output_cap":0},{"version":True},{"minimum":0},{"extra":1}):
            with self.subTest(change=change),self.assertRaises(TariffError):
                settle({**snapshot,**change},usage(1,1),reserved)

if __name__=="__main__": unittest.main()
