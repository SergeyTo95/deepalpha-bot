"""Inactive Agentix economy primitives; no routes, money movement or balance writes.

Only call verification with a server-fetched mainnet solidified receipt from
/walletsolidity/gettransactioninfobyid. Never accept receipts from clients.
One unique, never-reused deposit address per invoice is required. Persistence,
atomic consumption, authorization, reconciliation and compliance are rollout gates.
"""
from dataclasses import dataclass
import hashlib
import re

USDT_MAINNET = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
TRANSFER_TOPIC = "ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
MAX_UNITS = 2**63 - 1


class EconomyError(ValueError):
    pass


def units(value):
    if type(value) is not int or not 0 < value <= MAX_UNITS:
        raise EconomyError("invalid_positive_units")
    return value


def address_payload(address):
    if not isinstance(address, str) or len(address) != 34:
        raise EconomyError("invalid_tron_address")
    n = 0
    for char in address:
        if char not in ALPHABET:
            raise EconomyError("invalid_tron_address")
        n = n * 58 + ALPHABET.index(char)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    if len(raw) != 25 or raw[0] != 0x41:
        raise EconomyError("invalid_tron_address")
    digest = hashlib.sha256(hashlib.sha256(raw[:21]).digest()).digest()[:4]
    if raw[21:] != digest:
        raise EconomyError("invalid_tron_checksum")
    return raw[1:21].hex()


def hex_value(value, size):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-fA-F]{%d}" % size, value):
        raise EconomyError("invalid_hex")
    return value.lower()


@dataclass(frozen=True)
class DepositInvoice:
    invoice_id: str
    account_id: str
    recipient: str
    amount_sun: int  # USDT 6-decimal atomic units, not TRX
    credits: int
    created_ms: int
    expires_ms: int

    def __post_init__(self):
        if not self.invoice_id or not self.account_id:
            raise EconomyError("missing_invoice_identity")
        address_payload(self.recipient)
        units(self.amount_sun)
        units(self.credits)
        if type(self.created_ms) is not int or type(self.expires_ms) is not int or not 0 < self.created_ms < self.expires_ms:
            raise EconomyError("invalid_invoice_window")


@dataclass(frozen=True)
class VerifiedDeposit:
    invoice_id: str
    account_id: str
    txid: str
    log_index: int
    amount_sun: int
    credits: int


def verify_solidified_receipt(invoice, txid, receipt):
    """Validate a trusted RPC receipt; does not credit or consume anything."""
    txid = hex_value(txid, 64)
    if not isinstance(receipt, dict) or receipt.get("id", "").lower() != txid:
        raise EconomyError("receipt_missing_or_mismatch")
    status = receipt.get("receipt")
    if not isinstance(status, dict) or status.get("result") != "SUCCESS":
        raise EconomyError("execution_not_successful")
    if receipt.get("result") not in (None, "SUCCESS", "SUCESS"):
        raise EconomyError("execution_failed")
    ts = receipt.get("blockTimeStamp")
    block = receipt.get("blockNumber")
    if type(block) is not int or block < 1 or type(ts) is not int or not invoice.created_ms <= ts <= invoice.expires_ms:
        raise EconomyError("invalid_block_or_invoice_window")
    destination = address_payload(invoice.recipient)
    contract = address_payload(USDT_MAINNET)
    logs = receipt.get("log")
    if not isinstance(logs, list):
        raise EconomyError("missing_logs")
    matches = []
    for index, log in enumerate(logs):
        if not isinstance(log, dict) or not isinstance(log.get("address"), str):
            continue
        if log["address"].lower() not in (contract, "41" + contract):
            continue
        topics = log.get("topics")
        if not isinstance(topics, list) or len(topics) != 3:
            continue
        if not isinstance(topics[0], str) or topics[0].lower() != TRANSFER_TOPIC:
            continue
        sender = hex_value(topics[1], 64)
        receiver = hex_value(topics[2], 64)
        if sender[:24] != "0"*24 or receiver[:24] != "0"*24:
            raise EconomyError("invalid_address_padding")
        if receiver[24:] != destination:
            continue
        if sender[24:] in ("0"*40, destination):
            raise EconomyError("invalid_transfer_sender")
        amount = int(hex_value(log.get("data"), 64), 16)
        matches.append((index, amount))
    if len(matches) != 1 or matches[0][1] != invoice.amount_sun:
        raise EconomyError("payment_amount_or_event_mismatch")
    return VerifiedDeposit(invoice.invoice_id, invoice.account_id, txid, matches[0][0], invoice.amount_sun, invoice.credits)


@dataclass(frozen=True)
class UsageAllocation:
    charged: int
    platform: int
    developer: int


def allocate_usage(charged, platform_bps):
    """Integer credit split; rate must be an explicitly approved server setting."""
    units(charged)
    if type(platform_bps) is not int or not 0 <= platform_bps <= 10000:
        raise EconomyError("invalid_platform_rate")
    platform = charged * platform_bps // 10000
    return UsageAllocation(charged, platform, charged - platform)
