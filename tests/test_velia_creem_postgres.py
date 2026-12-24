"""Exercise real PostgreSQL row locks, unique constraints and transaction rollback."""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
import pytest
from services.velia_creem_billing import BillingService, BillingStore
from test_velia_creem_billing import API, NOW, SECRET, purchase, deliver, plan_checkout_api, live_upgrade, confirm_upgrade
from test_velia_creem_plan_change import approved_experiment


def test_postgres_sandbox_run_claim_prevents_duplicate_mutations_and_leaves_balance(postgres_billing,approved_experiment):
    from services.velia_creem_plan_change import SandboxRunStore,run_approved_sandbox_experiment
    _,connect=postgres_billing
    api,transport=approved_experiment
    runs=SandboxRunStore(connect)
    def execute(_):
        from services.velia_creem_billing import BillingError
        try:return run_approved_sandbox_experiment(api,runs)
        except BillingError as error:
            assert error.code=='sandbox_paid_source_plan_required'
            return None
    # Include concurrent first-time schema creation as well as claim locking.
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(execute,range(16)))
    assert any(r and r.get('state')=='observed' for r in results)
    assert len([call for call in transport.calls if call[0]=='POST'])==1
    with connect() as conn,conn.cursor() as cur:
        cur.execute('SELECT token_balance FROM users WHERE user_id=7')
        assert cur.fetchone()[0]==100
        cur.execute('SELECT COUNT(*) FROM velia_creem_charges')
        assert cur.fetchone()[0]==0
        cur.execute('SELECT COUNT(*) FROM velia_creem_sandbox_runs')
        assert cur.fetchone()[0]==1


def test_postgres_account_bound_test_purchase_is_isolated_and_idempotent(postgres_billing):
    from services.velia_creem_sandbox_account import SandboxAccountStore,SandboxAccountService
    from test_velia_creem_sandbox_account import AccountAPI
    _,connect=postgres_billing
    service=SandboxAccountService(SandboxAccountStore(connect),AccountAPI())
    service.checkout(7,'pro',str(uuid.uuid4()))
    service.api.complete()
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(lambda _:service.account(7),range(12)))
    assert all(r['test_token_balance']==3000 for r in results)
    assert service.account(8)['test_token_balance']==0
    with connect() as conn,conn.cursor() as cur:
        cur.execute('SELECT token_balance FROM users WHERE user_id=7')
        assert cur.fetchone()[0]==100
        cur.execute('SELECT COUNT(*) FROM velia_creem_charges')
        assert cur.fetchone()[0]==0
        cur.execute('SELECT COUNT(*) FROM velia_creem_sandbox_receipts')
        assert cur.fetchone()[0]==1


@pytest.fixture
def postgres_billing(monkeypatch):
    dsn = os.getenv('VELIA_CREEM_TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('PostgreSQL test DSN is supplied by the required billing CI job')
    import psycopg2
    from psycopg2 import sql
    schema = 'billing_test_' + uuid.uuid4().hex
    def connect():
        conn = psycopg2.connect(dsn, options='-c search_path=' + schema, connect_timeout=5)
        return conn
    admin = psycopg2.connect(dsn)
    try:
        with admin.cursor() as cur:
            cur.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        admin.commit()
        with connect() as conn, conn.cursor() as cur:
            cur.execute('CREATE TABLE users(user_id BIGINT PRIMARY KEY,token_balance BIGINT,subscription_until TIMESTAMPTZ,updated_at TIMESTAMPTZ)')
            cur.execute('INSERT INTO users(user_id,token_balance) VALUES (7,100),(8,50)')
        monkeypatch.setenv('VELIA_CREEM_WEBHOOK_SECRET', SECRET)
        service = BillingService(BillingStore(connect, clock=lambda: NOW), API(), ready=lambda: True)
        service.store.initialize()
        yield service, connect
    finally:
        admin.rollback()
        with admin.cursor() as cur:
            cur.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(schema)))
        admin.commit()
        admin.close()


def read_balance(connect, user=7):
    with connect() as conn, conn.cursor() as cur:
        cur.execute('SELECT token_balance FROM users WHERE user_id=%s', (user,))
        return cur.fetchone()[0]


def test_postgres_live_upgrade_grants_one_adjustment_despite_webhook_replays(postgres_billing,monkeypatch):
    service,connect,apply,_=live_upgrade(postgres_billing,monkeypatch)
    assert confirm_upgrade(service,service.preview_upgrade(7))['plus_upgrade']['status']=='pending'
    apply()
    obj={'id':'sub_example','last_transaction_id':'tran_upgrade'}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda i:deliver(service,event='evt_pg_upgrade_'+str(i),obj=obj),range(10)))
    assert sum(x['credits_granted'] for x in results)==900
    assert read_balance(connect)==2200 and read_balance(connect,8)==50
    assert service.account(7)['plan_code']=='pro'


def test_postgres_parallel_payments_refunds_and_account_isolation(postgres_billing):
    service, connect = postgres_billing
    purchase(service)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda i: deliver(service,event='evt_pg_'+str(i)),range(16)))
    assert sum(x.get('credits_granted',0) for x in results) == 1200
    assert read_balance(connect) == 1300
    assert read_balance(connect,8) == 50
    assert service.account(7)['plan_code'] == 'plus'
    service.api.values[('transactions','tran_example')].update(status='refunded')
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda i: deliver(service,kind='refund.created',event='evt_refund_pg_'+str(i),
            obj={'subscription':'sub_example','transaction':'tran_example'}),range(16)))
    assert read_balance(connect) == 100
    assert service.account(7)['plan_code'] == 'free'


def test_postgres_failed_delivery_rolls_back_balance_ledger_and_access(postgres_billing, monkeypatch):
    service, connect = postgres_billing
    purchase(service)
    original = service.store.refresh_access
    def fail(*args):
        raise RuntimeError('simulate interrupted transaction after credit update')
    monkeypatch.setattr(service.store,'refresh_access',fail)
    with pytest.raises(RuntimeError):
        deliver(service,event='evt_atomic')
    assert read_balance(connect) == 100
    with connect() as conn, conn.cursor() as cur:
        for table in ('velia_creem_charges','velia_creem_deliveries','velia_creem_subscriptions'):
            cur.execute('SELECT COUNT(*) FROM '+table)
            assert cur.fetchone()[0] == 0
    monkeypatch.setattr(service.store,'refresh_access',original)
    deliver(service,event='evt_atomic')
    assert read_balance(connect) == 1300


def test_postgres_concurrent_retry_claims_reuse_one_order_without_granting(postgres_billing):
    from copy import deepcopy
    from services.velia_creem_billing import BillingError
    service,connect=postgres_billing
    original=service.api.request
    posted=[]
    def lost_once(method,resource,**kwargs):
        if method=='POST' and resource=='checkouts':
            posted.append(deepcopy(kwargs['data']))
            if len(posted)==1:raise BillingError('billing_provider_timeout',502)
        return original(method,resource,**kwargs)
    service.api.request=lost_once
    with pytest.raises(BillingError):service.checkout(7,'plus',str(uuid.uuid4()))
    def retry(_):
        try:return service.checkout(7,'plus',str(uuid.uuid4()))
        except BillingError as error:
            assert error.code=='checkout_already_pending'
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(retry,range(16)))
    assert len(posted)==2 and posted[0]==posted[1]
    assert any(result and result['ok'] for result in results)
    assert read_balance(connect)==100
    with connect() as conn,conn.cursor() as cur:
        cur.execute('SELECT COUNT(*) FROM velia_creem_orders');assert cur.fetchone()[0]==1
        cur.execute('SELECT COUNT(*) FROM velia_creem_charges');assert cur.fetchone()[0]==0


def test_postgres_plan_switching_keeps_one_session_per_plan_during_parallel_clicks(postgres_billing):
    from services.velia_creem_billing import BillingError,PLANS
    service,connect=postgres_billing
    plan_checkout_api(service)
    plans=list(PLANS)
    def choose(i):
        try:return service.checkout(7,plans[i%3],str(uuid.uuid4()))
        except BillingError as error:
            assert error.code=='checkout_already_pending'
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(choose,range(30)))
    assert len(service.api.posts)==3
    assert len({r['checkout_url'] for r in results if r})==3
    assert len({service.checkout(7,p,str(uuid.uuid4()))['checkout_url'] for p in plans})==3
    assert len(service.api.posts)==3 and read_balance(connect)==100
    with connect() as conn,conn.cursor() as cur:
        cur.execute('SELECT COUNT(*) FROM velia_creem_orders');assert cur.fetchone()[0]==3
        cur.execute('SELECT COUNT(*) FROM velia_creem_subscriptions');assert cur.fetchone()[0]==0


def test_verified_refund_recovers_fraction_before_recording_gap(postgres_billing):
    from services import velia_credit_meter as meter
    service,connect=postgres_billing
    purchase(service)
    deliver(service,event='evt_fraction_paid')
    with connect() as conn,conn.cursor() as cur:
        meter.ensure_tables(cur)
        cur.execute("UPDATE users SET token_balance=0 WHERE user_id=7")
        cur.execute("INSERT INTO velia_credit_fractional_wallet(owner_id,remainder_units) VALUES (7,86)")
    service.api.values[('transactions','tran_example')].update(status='refunded')
    for i in range(2):
        deliver(service,kind='refund.created',event='evt_fraction_refund_'+str(i),
            obj={'subscription':'sub_example','transaction':'tran_example'})
    with connect() as conn,conn.cursor() as cur:
        cur.execute("SELECT remainder_units FROM velia_credit_fractional_wallet WHERE owner_id=7")
        assert cur.fetchone()[0]==0
        cur.execute("SELECT unrecovered,fractional_recovered_units FROM velia_creem_charges")
        assert cur.fetchone()==(1200,86)
        cur.execute("SELECT token_balance FROM users WHERE user_id=8")
        assert cur.fetchone()[0]==50
