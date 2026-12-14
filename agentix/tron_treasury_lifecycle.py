"""Explicit lifecycle for an existing aiohttp account-authority process."""
import asyncio
import logging

log = logging.getLogger(__name__)


def attach_treasury_loop(app, treasury, *, interval=15):
    """No new service; caller must explicitly enable and register after migrations."""
    if not treasury.enabled or not treasury.service.enabled:
        return False
    if type(interval) is not int or not 10 <= interval <= 300:
        raise ValueError("invalid_interval")
    if app.get("agentix_treasury_attached"):
        raise RuntimeError("treasury_already_attached")
    app["agentix_treasury_attached"] = True

    async def context(app):
        stop=asyncio.Event()

        async def loop():
            while not stop.is_set():
                try:
                    await asyncio.to_thread(treasury.tick, 5)
                except Exception:
                    log.warning("TRON treasury reconciliation unavailable")
                try:
                    await asyncio.wait_for(stop.wait(), timeout=interval)
                except asyncio.TimeoutError:
                    pass
        task=asyncio.create_task(loop(),name="agentix-tron-treasury")
        try:
            yield
        finally:
            stop.set()
            # Do not interrupt an active database settlement; process restarts
            # recover outstanding leases and settle idempotently.
            await task

    app.cleanup_ctx.append(context)
    return True
