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
