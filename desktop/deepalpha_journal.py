"""Curated public VELIA journal. Reads local hand-authored data, never imports forecasts."""
import argparse
import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

VERSION = 1
GENESIS = "0" * 64
MAX_BYTES = 3 * 1024 * 1024
MAX_ENTRIES = 2000
DOMAIN = b"VELIA/DEEPALPHA/PUBLIC-JOURNAL/1\x00"


def check_keys(obj, fields):
    if not isinstance(obj, dict) or set(obj) != set(fields.split()):
        raise ValueError("Unexpected or missing fields")


def canonical(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("ascii")


def receipt_hash(number, previous, payload):
    return hashlib.sha256(DOMAIN + canonical(
        {"sequence": number, "previous_sha256": previous, "payload": payload}
    )).hexdigest()


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError("Expected a whole-second ISO UTC timestamp")
    return datetime.fromisoformat(value)


def public_text(value, limit):
    if (not isinstance(value, str) or not 1 <= len(value) <= limit or value != value.strip()
            or any(not ch.isprintable() for ch in value)):
        raise ValueError("Invalid public text")


def verify(manifest, *, checkpoint=None):
    check_keys(manifest, "version head_sha256 entries")
    entries = manifest["entries"]
    if type(manifest["version"]) is not int or manifest["version"] != VERSION:
        raise ValueError("Unsupported manifest version")
    if not isinstance(entries, list) or len(entries) > MAX_ENTRIES:
        raise ValueError("Invalid journal length")
    previous, last_time = GENESIS, None
    heads = [GENESIS]
    forecasts, resolved, abstentions = {}, set(), set()
    for index, entry in enumerate(entries, 1):
        check_keys(entry, "sequence previous_sha256 receipt_sha256 payload")
        if type(entry["sequence"]) is not int or entry["sequence"] != index or entry["previous_sha256"] != previous:
            raise ValueError("Broken journal order or previous hash")
        payload = entry["payload"]
        if not isinstance(payload, dict):
            raise ValueError("Invalid receipt payload")
        forecast = payload.get("kind") == "forecast"
        if forecast:
            check_keys(payload, "kind id created_at question criteria resolve_not_before probability_bps")
        elif payload.get("kind") == "abstention":
            check_keys(payload, "kind id created_at question criteria resolve_not_before reason")
        elif payload.get("kind") == "settlement":
            check_keys(payload, "kind id created_at outcome reason")
        else:
            raise ValueError("Unknown receipt type")
        eid = payload["id"]
        if not isinstance(eid, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", eid):
            raise ValueError("Invalid forecast ID")
        now = timestamp(payload["created_at"])
        if last_time is not None and now < last_time:
            raise ValueError("Receipt times must not go backwards")
        last_time = now
        if forecast or payload["kind"] == "abstention":
            if eid in forecasts or eid in abstentions:
                raise ValueError("Forecast cannot be edited or replaced")
            public_text(payload["question"], 250)
            public_text(payload["criteria"], 800)
            lower = timestamp(payload["resolve_not_before"])
            if lower <= now:
                raise ValueError("Invalid resolution bound")
            if forecast:
                bps = payload["probability_bps"]
                if type(bps) is not int or not 0 <= bps <= 10000:
                    raise ValueError("Invalid probability")
                forecasts[eid] = lower
            else:
                public_text(payload["reason"], 400)
                abstentions.add(eid)
        else:
            if eid not in forecasts or eid in resolved or now < forecasts[eid]:
                raise ValueError("Unknown, already resolved, or premature settlement")
            if payload["outcome"] not in ("yes", "no", "void"):
                raise ValueError("Invalid settlement outcome")
            public_text(payload["reason"], 400)
            resolved.add(eid)
        previous = receipt_hash(index, previous, payload)
        if entry["receipt_sha256"] != previous:
            raise ValueError("Receipt digest mismatch")
        heads.append(previous)
    if manifest["head_sha256"] != previous:
        raise ValueError("Journal head mismatch")
    if checkpoint is not None:
        sequence, digest = checkpoint
        if (type(sequence) is not int or not 0 <= sequence < len(heads)
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                or heads[sequence] != digest):
            raise ValueError("Trusted checkpoint mismatch or truncated journal")
    return {"entries": len(entries), "forecasts": len(forecasts),
            "settlements": len(resolved), "abstentions": len(abstentions), "head_sha256": previous}


def append(manifest, payload):
    verify(manifest)
    sequence, previous = len(manifest["entries"]) + 1, manifest["head_sha256"]
    digest = receipt_hash(sequence, previous, payload)
    proposed = {"version": VERSION, "head_sha256": digest, "entries": [*manifest["entries"],
                {"sequence": sequence, "previous_sha256": previous, "receipt_sha256": digest,
                 "payload": payload}]}
    verify(proposed)
    return proposed


def _no_repeat(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _read(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Journal input size limit exceeded")
    return json.loads(raw, object_pairs_hook=_no_repeat)


def _save_new(path, manifest):
    # Exclusive creation. Existing files are never overwritten by this command.
    data = json.dumps(manifest, ensure_ascii=True, allow_nan=False, indent=2) + "\n"
    target = Path(path)
    if len(data.encode("ascii")) > MAX_BYTES:
        raise ValueError("Journal output size limit exceeded")
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="ascii", dir=target.parent, delete=False) as handle:
            temp = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temp, target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="action", required=True)
    check = subs.add_parser("verify")
    check.add_argument("manifest")
    check.add_argument("--trusted-checkpoint", nargs=2, metavar=("SEQUENCE", "SHA256"))
    add = subs.add_parser("append")
    add.add_argument("manifest")
    add.add_argument("payload")
    add.add_argument("output")
    add.add_argument("--confirm-first-party-public", action="store_true", required=True,
                     help="Attest this is reviewed public VELIA content, not user data or an automatic import.")
    args = cli.parse_args()
    try:
        manifest = _read(args.manifest)
        if args.action == "verify":
            cp = args.trusted_checkpoint
            result = verify(manifest, checkpoint=(int(cp[0]), cp[1]) if cp else None)
        else:
            proposed = append(manifest, _read(args.payload))
            _save_new(args.output, proposed)
            result = verify(proposed)
    except (OSError, ValueError, TypeError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
