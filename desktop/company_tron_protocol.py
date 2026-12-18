"""Shared bounded internal Company TRON protocol; no network configuration here."""
import json
import os

FLAG="VELIA_COMPANY_TRON_ENABLED"
TOKEN="VELIA_COMPANY_TRON_BRIDGE_TOKEN"
PATH="/internal/company-tron"
MAX_RECEIPT=262144


def enabled(env=None):
    source=os.environ if env is None else env
    return str(source.get(FLAG,"")).strip().lower()=="true"


def secret(env=None):
    source=os.environ if env is None else env
    raw=source.get(TOKEN,"")
    return raw if isinstance(raw,str) and 40<=len(raw)<=180 and raw.isascii() and not any(c.isspace() for c in raw) else None


async def read_json(stream,limit):
    data=bytearray()
    async for block in stream.iter_chunked(8192):
        data.extend(block)
        if len(data)>limit:
            raise ValueError("oversized_body")
    return json.loads(data)
