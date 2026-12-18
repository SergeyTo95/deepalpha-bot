import asyncio
from pathlib import Path

from aiohttp import web

from services.payments.chains.solana import SolanaUSDTAdapter
from services.payments.chains.ton import TonUSDTAdapter
from services.payments.chains.tron import TronUSDTAdapter
from services.payments.config import (
    CANONICAL_USDT_IDENTIFIERS,
    NetworkConfig,
    USDT_DECIMALS,
)
import services.velia_usdt_checkout_routes as checkout_routes
import services.velia_usdt_checkout_service as checkout


def _config(network: str, deposit: str = "deposit") -> NetworkConfig:
    canonical = CANONICAL_USDT_IDENTIFIERS[network]
    assert canonical
    return NetworkConfig(
        network=network,
        asset="USDT",
        enabled=True,
        rpc_url="https://rpc.invalid.example",
        asset_identifier=canonical,
        canonical_asset_identifier=canonical,
        deposit_address=deposit,
        asset_decimals=USDT_DECIMALS,
    )


def test_catalog_lists_only_single_pilot_price_and_keeps_legacy_fulfillment(monkeypatch):
    monkeypatch.delenv("VELIA_USDT_CHECKOUT_ENABLED", raising=False)
    monkeypatch.setattr(checkout, "configured_phase1_networks",
                        lambda: {"tron": _config("tron"), "solana": _config("solana")})
    catalog = checkout.usdt_checkout_catalog()
    assert catalog["discount_percent"] == 20
    assert catalog["discount_label"] == "USDT -20%"
    assert catalog["checkout_enabled"] is False
    assert [n["network"] for n in catalog["networks"]] == ["tron"]
    pack, = catalog["products"]
    assert (pack["code"], pack["kind"], pack["credits"]) == ("credits_800", "credits", 800)
    assert (pack["store_price_usd"], pack["usdt_price"]) == ("12.99", "10.39")
    assert checkout.USDT_PRODUCTS["credits_800"].credits == 800
    assert checkout.USDT_PRODUCTS["credits_800"].usdt_price == checkout.Decimal("9.09")
    assert checkout.USDT_PRODUCTS["plus"].usdt_price == checkout.Decimal("10.49")
    monkeypatch.setattr(checkout, "crypto_checkout_enabled", lambda: True)
    assert checkout.usdt_checkout_catalog()["checkout_enabled"] is False
    monkeypatch.setenv("VELIA_USDT_TRON_PILOT_READY", "true")
    monkeypatch.setattr(checkout, "configured_phase1_networks", lambda: {"solana": _config("solana")})
    assert checkout.usdt_checkout_catalog()["checkout_enabled"] is False


def test_quote_rejects_other_products_and_networks_without_db(monkeypatch):
    def unexpected_db():
        raise AssertionError("blocked quote must not reach DB")
    monkeypatch.setattr(checkout, "get_connection", unexpected_db)
    monkeypatch.setattr(checkout, "crypto_checkout_enabled", lambda: False)
    def quote(code, network="tron"):
        return checkout.create_usdt_payment_intent(
            user_id=12, product_code=code, network=network, idempotency_key="test")
    assert quote("credits_250")["error"] == "unknown_product"
    assert quote("plus")["error"] == "unknown_product"
    assert quote("credits_800", "solana")["error"] == "unsupported_usdt_network"
    assert quote("credits_800")["error"] == "usdt_checkout_disabled"


def test_quote_stores_exact_pilot_amount_and_keeps_inflight_quotes(monkeypatch):
    monkeypatch.setenv("VELIA_USDT_TRON_PILOT_READY", "true")
    monkeypatch.setattr(checkout, "crypto_checkout_enabled", lambda: True)
    monkeypatch.setattr(checkout, "configured_phase1_networks", lambda: {"tron": _config("tron")})
    monkeypatch.setattr(checkout.secrets, "randbelow", lambda _: 136)
    class Db:
        row = None
        existing = None
        inserted = None
        def cursor(self, **kwargs):
            return self
        def execute(self, query, params):
            if "idempotency_key=%s" in query:
                self.row = self.existing
            elif "SELECT 1 FROM users" in query:
                self.row = {"user": 12}
            elif "COUNT(*)" in query:
                self.row = {"active_count": 0}
            elif "expected_amount_atomic=%s" in query:
                assert params[2] == 10390137
                self.row = None
            elif "INSERT INTO" in query:
                self.inserted = params
                self.row = {"user_id": params[1], "network": params[3],
                            "expected_amount_asset": params[5], "expected_amount_atomic": params[6]}
        def fetchone(self): return self.row
        def commit(self): pass
        def close(self): pass
        def rollback(self): pass
    db = Db()
    monkeypatch.setattr(checkout, "get_connection", lambda: db)
    def quote():
        return checkout.create_usdt_payment_intent(
            user_id=12, product_code="credits_800", network="tron", idempotency_key="test")
    result = quote()
    assert result["created"] is True
    assert result["intent"]["amount_usdt"] == "10.390137"
    assert db.inserted[4] == checkout.Decimal("10.39")
    assert '"discount_percent": 20' in db.inserted[-1]
    db.existing = {"user_id": 12, "expected_amount_asset": "9.090456",
                   "expected_amount_atomic": 9090456}
    retry = quote()
    assert retry["created"] is False
    assert retry["intent"]["amount_usdt"] == "9.090456"


def test_checkout_page_displays_offer_without_payment_instructions_when_closed(monkeypatch):
    monkeypatch.setattr(checkout, "crypto_checkout_enabled", lambda: False)
    monkeypatch.setattr(checkout, "configured_phase1_networks", lambda: {"tron": _config("tron")})
    html = checkout_routes._checkout_page(checkout.usdt_checkout_catalog(), "csrf-test")
    assert "−20%" in html
    assert "Базовая цена <s>$12.99</s>" in html
    assert "10.39 USDT" in html
    assert "Адрес оплаты не выдаётся" in html
    assert "VELIA Plus" not in html
    assert "Счёт создан" not in html
    assert "−30%" not in html
    assert "disabled>Оплатить USDT" in html


def test_quote_source_uses_locked_unique_micro_usdt_fingerprint_and_abuse_guards():
    source = Path("services/velia_usdt_checkout_service.py").read_text(encoding="utf-8")
    assert "pg_advisory_xact_lock" in source
    assert "secrets.randbelow(999) + 1" in source
    assert "expected_amount_atomic=%s" in source
    assert "amount_fingerprint_atomic" in source
    assert "QUOTE_EXPIRY_MINUTES = 30" in source
    assert "MAX_OPEN_INTENTS_PER_USER = 5" in source
    assert "too_many_open_payment_intents" in source
    assert "active_plan_downgrade_not_supported" in source
    assert "plan_code='pro'" in source
    assert "subscription_until > NOW()" in source


def test_tron_adapter_accepts_only_canonical_confirmed_recipient(monkeypatch):
    config = _config("tron", "TDeposit")
    adapter = TronUSDTAdapter(config)
    monkeypatch.setattr(
        adapter,
        "_fetch",
        lambda: {
            "data": [
                {
                    "transaction_id": "tx-tron-1",
                    "from": "TSender",
                    "to": "TDeposit",
                    "value": "10490137",
                    "block_timestamp": 2_000_000_000_000,
                    "token_info": {"address": CANONICAL_USDT_IDENTIFIERS["tron"]},
                },
                {
                    "transaction_id": "fake-token",
                    "from": "TSender",
                    "to": "TDeposit",
                    "value": "10490137",
                    "block_timestamp": 2_000_000_000_000,
                    "token_info": {"address": "TFake"},
                },
            ]
        },
    )
    result = asyncio.run(adapter.poll(None))
    assert len(result.transfers) == 1
    transfer = result.transfers[0]
    assert transfer.tx_hash == "tx-tron-1"
    assert transfer.amount_atomic == 10490137
    assert transfer.recipient_address == "TDeposit"
    assert transfer.finality == "finalized"


def test_solana_adapter_uses_finalized_owner_mint_delta(monkeypatch):
    config = _config("solana", "DepositOwner")
    adapter = SolanaUSDTAdapter(config)

    def fake_rpc(method, params):
        if method == "getSignaturesForAddress":
            return [{"signature": "sig1", "err": None, "slot": 55, "blockTime": 2_000_000_000}]
        if method == "getTransaction":
            return {
                "slot": 55,
                "blockTime": 2_000_000_000,
                "meta": {
                    "err": None,
                    "preTokenBalances": [
                        {
                            "owner": "DepositOwner",
                            "mint": CANONICAL_USDT_IDENTIFIERS["solana"],
                            "uiTokenAmount": {"amount": "1000000"},
                        }
                    ],
                    "postTokenBalances": [
                        {
                            "owner": "DepositOwner",
                            "mint": CANONICAL_USDT_IDENTIFIERS["solana"],
                            "uiTokenAmount": {"amount": "11490137"},
                        }
                    ],
                },
            }
        raise AssertionError(method)

    monkeypatch.setattr(adapter, "_rpc", fake_rpc)
    result = adapter._poll_sync(None)
    assert len(result.transfers) == 1
    assert result.transfers[0].amount_atomic == 10490137
    assert result.transfers[0].finality == "finalized"
    assert result.next_cursor == "sig1"


def test_ton_adapter_filters_master_and_aborted_transfers(monkeypatch):
    config = _config("ton", "EQDeposit")
    adapter = TonUSDTAdapter(config)
    monkeypatch.setattr(
        adapter,
        "_fetch",
        lambda cursor: {
            "jetton_transfers": [
                {
                    "transaction_hash": "ton-tx-1",
                    "transaction_lt": "100",
                    "transaction_now": 2_000_000_000,
                    "source": "EQSender",
                    "destination": "EQDeposit",
                    "amount": "20990111",
                    "query_id": "1",
                    "jetton_master": CANONICAL_USDT_IDENTIFIERS["ton"],
                    "transaction_aborted": False,
                },
                {
                    "transaction_hash": "ton-fake",
                    "transaction_lt": "101",
                    "transaction_now": 2_000_000_001,
                    "source": "EQSender",
                    "destination": "EQDeposit",
                    "amount": "20990111",
                    "query_id": "2",
                    "jetton_master": "EQFake",
                    "transaction_aborted": False,
                },
            ]
        },
    )
    result = asyncio.run(adapter.poll(None))
    assert len(result.transfers) == 1
    assert result.transfers[0].tx_hash == "ton-tx-1"
    assert result.transfers[0].amount_atomic == 20990111
    assert result.transfers[0].finality == "finalized"


def test_usdt_routes_register_direct_web_and_separate_mobile_api():
    class MobileStub:
        @staticmethod
        def _mobile_api_available():
            return True

        @staticmethod
        def _require_mobile_auth(_request):
            return None

    app = web.Application()
    checkout_routes.setup_velia_usdt_checkout_routes(app, MobileStub, lambda _request: 0)
    paths = {(route.method, route.resource.canonical) for route in app.router.routes()}
    assert ("GET", "/velia/pay") in paths
    assert ("POST", "/velia/pay") in paths
    assert ("GET", "/mobile-api/v1/economy/usdt/catalog") in paths
    assert ("GET", "/mobile-api/v1/economy/usdt/history") in paths
    assert ("POST", "/mobile-api/v1/economy/usdt/intents") in paths


def test_crypto_runtime_has_fulfillment_and_no_signing_capability():
    runtime = Path("services/payments/live_runtime.py").read_text(encoding="utf-8")
    worker = Path("services/payments/worker.py").read_text(encoding="utf-8")
    assert 'transfer.finality != "finalized"' in runtime
    assert "created_at <= to_timestamp" in runtime
    assert "expires_at" in runtime
    assert "status='fulfilled'" in runtime
    assert "velia_user_commercial_state" in runtime
    assert "UPDATE users SET token_balance" in runtime
    assert '"signing_capability": False' in worker
    assert "private_key" not in runtime.lower()
    assert "mnemonic" not in runtime.lower()
