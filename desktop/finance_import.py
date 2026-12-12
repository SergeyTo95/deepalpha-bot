"""Preview explicit CSV rows only. No persistence, inference, or external transfer."""
import csv
import io
from desktop.finance import amount, currency, day, text, fail, today

HEADER = ["date", "kind", "amount", "currency", "account_id", "category"]
KINDS = {"revenue", "expense", "transfer_in", "transfer_out", "financing_in", "financing_out", "investment_in", "investment_out"}


def preview_csv(source):
    if not isinstance(source, str) or len(source.encode("utf-8")) > 48000:
        fail("finance_import_too_large")
    reader = csv.DictReader(io.StringIO(source, newline=""), strict=True)
    if reader.fieldnames != HEADER:
        fail("finance_import_invalid_columns")
    rows, seen, duplicates = [], set(), 0
    for row in reader:
        if len(rows) >= 200:
            fail("finance_import_too_many_rows")
        if set(row) != set(HEADER) or any(v is None for v in row.values()):
            fail("finance_import_invalid_row")
        if day(row["date"]) > today() or row["kind"] not in KINDS or amount(row["amount"]) <= 0:
            fail("finance_import_invalid_row")
        currency(row["currency"])
        text(row["account_id"], 100)
        text(row["category"], 100)
        key = tuple(row[k] for k in HEADER)
        duplicate = key in seen
        seen.add(key)
        duplicates += int(duplicate)
        rows.append({**row, "possible_duplicate": duplicate})
    if not rows:
        fail("finance_import_empty")
    return {"rows": rows, "possible_duplicates": duplicates, "saved": False,
            "requires_review": True, "reconciled": False}


def prepare_import(snapshot, source, revision, operation_id):
    """Preview exact atomic append. No balance edits, implicit account creation or deletion."""
    import hashlib
    import json
    import re
    from copy import deepcopy
    from desktop.finance import validate_snapshot
    if not isinstance(revision,str) or not re.fullmatch(r"[0-9a-f]{32}",revision):
        fail("finance_invalid_revision")
    if not isinstance(operation_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}",operation_id):
        fail("finance_invalid_operation")
    if snapshot is None:
        fail("finance_snapshot_required")
    candidate = deepcopy(validate_snapshot(snapshot))
    incoming = preview_csv(source)
    accounts = {a["id"]:a for a in candidate["accounts"]}
    def identity(row):
        return (row["account_id"],row["date"],row["kind"],amount(row["amount"]),row.get("category",""))
    existing = {identity(t) for t in candidate["transactions"]}
    ids = {t["id"] for t in candidate["transactions"]}
    added = []
    for index,row in enumerate(incoming["rows"]):
        account = accounts.get(row["account_id"])
        if account is None or account["currency"] != row["currency"]:
            fail("finance_import_account_mismatch")
        if not day(candidate["period_start"]) <= day(row["date"]) <= day(candidate["period_end"]):
            fail("finance_import_period_mismatch")
        item = {k:row[k] for k in ("account_id","date","kind","amount","category")}
        item["id"] = "csv-" + hashlib.sha256((operation_id+":"+str(index)).encode()).hexdigest()[:32]
        item["amount"] = format(amount(item["amount"]), "f")
        if item["id"] in ids or identity(item) in existing:
            fail("finance_import_possible_duplicate")
        ids.add(item["id"])
        existing.add(identity(item))
        added.append(item)
    candidate["transactions"].extend(added)
    candidate = validate_snapshot(candidate)
    digest = hashlib.sha256(json.dumps({"revision":revision,"operation_id":operation_id,
        "rows":added},ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return candidate, {"preview_hash":digest,"revision":revision,"operation_id":operation_id,
                        "count":len(added),"rows":added,"saved":False,"reconciled":False}
