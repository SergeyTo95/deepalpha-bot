"""Pure filter for finalized TRON Solidity-node receipts. No network.

Only call with an authoritative gettransactioninfobyid response for the requested
transaction. Receipt fields alone cannot authenticate a third-party JSON input.
"""
from dataclasses import dataclass
import re

from desktop.company_tron import BASE58, TRON_USDT, _address

TRANSFER_TOPIC = "ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
HEX64 = re.compile(r"[0-9a-fA-F]{64}\Z")
HEX40 = re.compile(r"[0-9a-fA-F]{40}\Z")
MAX_LOGS = 256
MAX_ATOMIC = 10_000_009_999


@dataclass(frozen=True)
class VerifiedTronEvent:
    network: str
    asset: str
    tx_hash: str
    transfer_index: int
    recipient_address: str
    amount_atomic: int
    block_timestamp: int
    confirmations: int = 1
    finality: str = "finalized"


def _evm_address(b58):
    if not _address(b58):
        raise ValueError("invalid TRON address")
    n=0
    for c in b58:
        n=n*58+BASE58.index(c)
    return n.to_bytes(25,"big")[1:21].hex()


def _topic_address(v):
    if not isinstance(v,str) or not HEX64.fullmatch(v) or v[:24]!="0"*24:
        raise ValueError("invalid TRC20 indexed address")
    return v[24:].lower()


def parse_solidity_receipt(raw, *, expected_txid, receiver):
    """Returns corporate USDT transfers using true original log positions.

    A success response from the Solidity endpoint proves finality only if its
    transport/source is independently trusted; this function never fetches.
    """
    target = _evm_address(receiver)
    asset = _evm_address(TRON_USDT)
    if (not isinstance(expected_txid,str) or not HEX64.fullmatch(expected_txid)
            or not isinstance(raw,dict) or not isinstance(raw.get("id"),str)
            or raw["id"].lower()!=expected_txid.lower()
            or raw.get("result") not in (None,"SUCCESS","SUCESS")
            or not isinstance(raw.get("receipt"),dict) or raw["receipt"].get("result")!="SUCCESS"):
        raise ValueError("unconfirmed, failed or mismatched TRON transaction receipt")
    ms=raw.get("blockTimeStamp")
    height=raw.get("blockNumber")
    logs=raw.get("log",[])
    if (type(ms) is not int or not 1_500_000_000_000 <= ms <= 4_102_444_800_000
            or type(height) is not int or height<=0 or not isinstance(logs,list) or len(logs)>MAX_LOGS):
        raise ValueError("invalid TRON receipt metadata")
    out=[]
    for idx,item in enumerate(logs):
        if not isinstance(item,dict) or not isinstance(item.get("address"),str) or not HEX40.fullmatch(item["address"]):
            raise ValueError("invalid TRON receipt log")
        if item["address"].lower()!=asset:
            continue
        topics=item.get("topics")
        if not isinstance(topics,list) or len(topics)>4:
            raise ValueError("invalid canonical token log topics")
        if not topics:
            continue
        if not isinstance(topics[0],str) or not HEX64.fullmatch(topics[0]):
            raise ValueError("invalid canonical token log signature")
        if topics[0].lower()!=TRANSFER_TOPIC:
            continue
        if len(topics)!=3 or not isinstance(item.get("data"),str) or not HEX64.fullmatch(item["data"]):
            raise ValueError("invalid canonical Transfer event")
        sender, recipient=_topic_address(topics[1]), _topic_address(topics[2])
        amount=int(item["data"],16)
        if recipient!=target or sender=="0"*40 or not 0<amount<=MAX_ATOMIC:
            continue
        out.append(VerifiedTronEvent("tron","USDT",expected_txid.lower(),idx,receiver,amount,ms//1000))
    return tuple(out)

