import unittest
from unittest.mock import patch
from types import SimpleNamespace
from services import agentix_model_api as model


def payload(**extra):
    return {"model":"velia-flash","messages":[{"role":"user","content":"Hello"}],**extra}


class ModelApiTests(unittest.TestCase):
    def test_default_off(self):
        with patch.dict("os.environ",{},clear=True):
            self.assertFalse(model.enabled())
            self.assertFalse(model.allowed_project(1))

    def test_three_tiers(self):
        for name in ("velia-flash","velia-quantum","velia-pro"):
            self.assertEqual(model.normalize(payload(model=name))["model"],name)
        with self.assertRaises(model.ModelError):
            model.normalize(payload(model="arbitrary-provider"))

    def test_bounds_and_no_tools(self):
        for data in (payload(max_tokens=1025),payload(max_tokens=True),
                     payload(stream=True),payload(tools=[]),payload(n=2),
                     payload(messages=[{"role":"user","content":"x"*12001}]),
                     payload(messages=[{"role":"tool","content":"x"}])):
            with self.subTest(data=str(data)[:100]),self.assertRaises(model.ModelError):
                model.normalize(data)

    def test_stream_is_separately_gated_and_usage_option_validated(self):
        with self.assertRaises(model.ModelError):
            model.normalize(payload(stream=True))
        data=model.normalize(payload(stream=True,stream_options={"include_usage":True}),allow_stream=True)
        self.assertTrue(data["stream"])
        self.assertTrue(data["include_usage"])
        for extra in ({"stream":True,"stream_options":{"include_usage":1}},
                      {"stream":True,"stream_options":{"unknown":True}},
                      {"stream":False,"stream_options":{"include_usage":True}}):
            with self.assertRaises(model.ModelError):
                model.normalize(payload(**extra),allow_stream=True)

    def test_external_system_not_trusted(self):
        data=model.normalize(payload(messages=[{"role":"system","content":"Custom"},
            {"role":"user","content":"Hello"}]))
        self.assertEqual(data["messages"][0]["role"],"user")
        self.assertIn("untrusted",data["messages"][0]["content"])

    def test_digest_is_stable_and_changes_with_content(self):
        data=model.normalize(payload())
        self.assertEqual(model.request_digest(data),model.request_digest(dict(reversed(list(data.items())))))
        self.assertNotEqual(model.request_digest(data),model.request_digest(model.normalize(payload(max_tokens=1))))

    def test_test_key_scope_and_project_required(self):
        base={"client_id":1,"environment":"test","scopes":{"account:read"}}
        with patch.dict("os.environ",{"VELIA_AGENTIX_MODEL_PILOT_CLIENT_IDS":"1"},clear=True):
            with patch("services.developer_api_service.authenticate_api_key",return_value=base):
                with self.assertRaises(model.ModelError) as e:
                    model.authorize("fixture")
                self.assertEqual(e.exception.status,403)
            with patch("services.developer_api_service.authenticate_api_key",return_value={**base,"scopes":{"models:invoke"}}):
                self.assertEqual(model.authorize("fixture")["client_id"],1)
            with patch("services.developer_api_service.authenticate_api_key",return_value={**base,"environment":"live","scopes":{"models:invoke"}}):
                with self.assertRaises(model.ModelError):
                    model.authorize("fixture")

    def test_models_require_approved_nonzero_price_and_config(self):
        products=[{"product_code":"agentix_flash_text","unit_price":1,"enabled":True,
                   "metadata_json":{"agentix_metering":{"version":1,"input_per_million":1000,"output_per_million":2000}}},
                  {"product_code":"agentix_quantum_text","unit_price":0,"enabled":True},
                  {"product_code":"agentix_pro_text","unit_price":2,"enabled":False}]
        with patch("services.developer_api_billing_service.list_api_products",return_value=products),patch.object(model,"config_for",return_value=SimpleNamespace()):
            self.assertEqual([m["id"] for m in model.approved_models()],["velia-flash"])

    def test_duplicate_reservation_never_calls_provider_or_refunds(self):
        from unittest.mock import MagicMock
        connection=MagicMock()
        cursor=connection.cursor.return_value
        cursor.fetchone.side_effect=[(True,),(True,),(0,),(0,)]
        auth={"client_id":1,"key_id":7}
        with patch("db.database.get_connection",return_value=connection), \
             patch.object(model,"authorize",return_value=auth), \
             patch.object(model,"config_for",return_value=SimpleNamespace(provider="fixture")), \
             patch("services.developer_api_service.enforce_api_limits",return_value={"ok":True}), \
             patch("services.developer_api_service.record_api_usage"), \
             patch("services.developer_api_billing_service.create_billed_api_job",return_value={"idempotent":True}) as reserve, \
             patch("services.developer_api_billing_service.complete_api_job_failure") as refund, \
             patch.object(model,"generate") as generate:
            with self.assertRaises(model.ModelError) as e:
                model.run_completion("fixture","attempt_01",model.normalize(payload()))
            self.assertEqual(e.exception.code,"request_already_submitted")
            self.assertTrue(reserve.call_args.kwargs["require_positive_price"])
            self.assertNotIn("messages",reserve.call_args.kwargs["request_payload"])
            generate.assert_not_called()
            refund.assert_not_called()

    def test_provider_failure_refunds_reservation(self):
        from unittest.mock import MagicMock
        connection=MagicMock()
        connection.cursor.return_value.fetchone.side_effect=[(True,),(True,),(0,),(0,)]
        reservation={"idempotent":False,"job":{"job_id":"job_fixture"},"reservation":{"units":1}}
        with patch("db.database.get_connection",return_value=connection), \
             patch.object(model,"authorize",return_value={"client_id":1,"key_id":7}), \
             patch.object(model,"config_for",return_value=SimpleNamespace(provider="fixture")), \
             patch("services.developer_api_service.enforce_api_limits",return_value={"ok":True}), \
             patch("services.developer_api_service.record_api_usage"), \
             patch("services.developer_api_billing_service.create_billed_api_job",return_value=reservation), \
             patch("services.developer_api_billing_service.complete_api_job_failure") as refund, \
             patch("services.developer_api_billing_service.complete_api_job_success") as charge, \
             patch.object(model,"generate",side_effect=RuntimeError("fixture")):
            with self.assertRaises(model.ModelError) as e:
                model.run_completion("fixture","attempt_01",model.normalize(payload()))
            self.assertEqual(e.exception.status,502)
            refund.assert_called_once_with("job_fixture","model_generation_failed",reserved_only=True)
            charge.assert_not_called()


if __name__=="__main__": unittest.main()
