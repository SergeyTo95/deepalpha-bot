"""TRON checkout qualification gate; default off. No signing or payment writes."""
import os

from agentix.economy_draft import EconomyError, USDT_MAINNET, address_payload


def release_qualified(env=None):
    env=os.environ if env is None else env
    return str(env.get("VELIA_TRON_RELEASE_QUALIFIED","")).strip().lower()=="true"


def worker_ready(cur, config, *, env=None):
    """Same-database heartbeat is necessary, not sufficient for activation."""
    if not release_qualified(env) or not config.configured:
        return False
    try:
        address_payload(config.deposit_address)
    except EconomyError:
        return False
    if config.deposit_address==USDT_MAINNET:
        return False
    cur.execute("""SELECT 1 FROM velia_payment_worker_state
        WHERE network='tron' AND asset='USDT' AND enabled=TRUE
          AND mode='usdt_watch_only_v1' AND status='running'
          AND last_error_code IS NULL
          AND last_poll_at >= NOW() - INTERVAL '120 seconds'
          AND last_success_at >= NOW() - INTERVAL '120 seconds'
          AND last_poll_at <= NOW() AND last_success_at <= NOW()""")
    return cur.fetchone() is not None
