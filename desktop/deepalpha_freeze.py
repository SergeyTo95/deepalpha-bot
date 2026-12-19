"""Verify a preregistered forecast batch with independent RFC 3161 receipts, offline."""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from desktop.deepalpha_eval_strict import _check_keys, _read, _snapshot, _time
from desktop.deepalpha_replay import compare

MAX_RECEIPT = 64 * 1024
TIMESTAMP = re.compile(
    r"^Time stamp: ([A-Z][a-z]{2} +\d{1,2} \d{2}:\d{2}:\d{2}(?:\.\d{1,6})? \d{4}) GMT$",
    re.MULTILINE,
)


def _exec(args):
    return subprocess.run(["openssl", "ts", *args], check=True, capture_output=True,
                          text=True, timeout=12, env={**os.environ, "LC_ALL": "C"}).stdout


def verify_receipt(data, reply, trust):
    """Verify against an independently provisioned TSA trust bundle, not a supplied cert."""
    with Path(reply).open("rb") as f:
        receipt = f.read(MAX_RECEIPT + 1)
    if not 1 <= len(receipt) <= MAX_RECEIPT:
        raise ValueError("Invalid timestamp response size")
    with tempfile.TemporaryDirectory(prefix="deepalpha-ts-") as tmp:
        # Use the same exact bytes for signature verification and timestamp extraction.
        saved = Path(tmp) / "receipt.tsr"
        saved.write_bytes(receipt)
        verification = _exec(["-verify", "-digest", sha256(data).hexdigest(),
            "-in", str(saved), "-CAfile", str(trust), "-CApath", tmp])
        if verification.strip() != "Verification: OK":
            raise ValueError("Timestamp signature was not verified")
        details = _exec(["-reply", "-in", str(saved), "-text"])
    matches = TIMESTAMP.findall(details)
    if len(matches) != 1 or not re.search(r"^Hash Algorithm: sha256$", details, re.MULTILINE):
        raise ValueError("Missing SHA-256 or ambiguous signed timestamp")
    stamp = " ".join(matches[0].split())
    fmt = "%b %d %H:%M:%S.%f %Y" if "." in stamp else "%b %d %H:%M:%S %Y"
    return datetime.strptime(stamp, fmt).replace(tzinfo=timezone.utc)


def _parse(data):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError("Duplicate JSON field")
            out[key] = value
        return out
    return json.loads(data, object_pairs_hook=unique)


def run(manifest_raw, batch_raw, outcomes_raw, *, registered, sealed, as_of):
    """Compare exact receipted bytes; outcome file must be separate and complete."""
    registration = _parse(manifest_raw)
    _check_keys(registration, "cohort models evidence_protocol")
    manifest = registration["cohort"]
    batch = _parse(batch_raw)
    outcomes = _parse(outcomes_raw)
    _check_keys(batch, "manifest_sha256 models evidence_protocol rows")
    _check_keys(batch["models"], "current candidate")
    if any(batch[key] != registration[key] for key in ("models", "evidence_protocol")):
        raise ValueError("Model revisions and evidence protocol must match preregistration")
    labels = [batch["models"]["current"], batch["models"]["candidate"], batch["evidence_protocol"]]
    if any(not isinstance(label, str) or not 1 <= len(label.strip()) <= 160 for label in labels):
        raise ValueError("Specify both model revisions and the evidence protocol")
    if batch["manifest_sha256"] != sha256(manifest_raw).hexdigest():
        raise ValueError("Forecast batch is bound to a different cohort")
    events = manifest["events"]
    if not isinstance(events, list) or not events:
        raise ValueError("Empty study cohort")
    if not _time(manifest["registered_at"]) <= registered < sealed <= _time(as_of):
        raise ValueError("Unexpected chronology of signed receipts")
    max_age = manifest["max_snapshot_age_seconds"]
    if type(max_age) is not int or not 1 <= max_age <= 3600:
        raise ValueError("Invalid snapshot maximum age")
    expires = {e["event_id"]: (_time(e["freeze_at"]), e["contract_id"]) for e in events}
    if len(expires) != len(events) or any(sealed > cutoff for cutoff, _ in expires.values()):
        raise ValueError("Forecast receipt came after a registered deadline")
    if not isinstance(batch["rows"], list) or not isinstance(outcomes, list):
        raise ValueError("Expected forecast and outcome rows")
    if len(batch["rows"]) != len(events) or len(outcomes) != len(events):
        raise ValueError("Each file must include every registered event, including nulls")
    settlements = {}
    for row in outcomes:
        _check_keys(row, "event_id resolution")
        eid = row["event_id"]
        if eid in settlements or eid not in expires:
            raise ValueError("Duplicate or unregistered outcome")
        settlements[eid] = row["resolution"]
    joined = []
    for row in batch["rows"]:
        _check_keys(row, "event_id current candidate market")
        eid = row["event_id"]
        if eid not in expires or eid not in settlements:
            raise ValueError("Duplicate or unregistered forecast")
        freeze, contract = expires[eid]
        for key in ("current", "candidate", "market"):
            observation = row[key]
            _snapshot(observation, contract, freeze, timedelta(seconds=max_age), candidate=key != "market")
            if observation is not None and not (
                registered <= _time(observation["observed_at"]) <= _time(observation["recorded_at"]) <= sealed
            ):
                raise ValueError("Snapshot is outside witnessed collection window")
        joined.append({**row, "resolution": settlements.pop(eid)})
    output = compare(manifest, joined, as_of=as_of)
    output["registration_receipt_time"] = registered.isoformat()
    output["forecast_receipt_time"] = sealed.isoformat()
    output["models"] = batch["models"]
    output["evidence_protocol"] = batch["evidence_protocol"]
    output["limitations"].append(
        "The receipts establish data existence before cutoff, not data rights, label truth, or unrecorded runs."
    )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "forecasts", "outcomes", "manifest-receipt", "forecast-receipt", "tsa-ca", "as-of"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    try:
        manifest, batch, outcomes = map(_read, (args.manifest, args.forecasts, args.outcomes))
        registered = verify_receipt(manifest, args.manifest_receipt, args.tsa_ca)
        sealed = verify_receipt(batch, args.forecast_receipt, args.tsa_ca)
        result = run(manifest, batch, outcomes, registered=registered, sealed=sealed, as_of=args.as_of)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as e:
        parser.error("Timestamp verification failed" if isinstance(e, subprocess.SubprocessError) else str(e))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
