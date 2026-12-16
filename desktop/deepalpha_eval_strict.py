"""Strict offline forecast evaluation; reads supplied files, never the network."""
import argparse
from datetime import timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random
import re

from desktop.deepalpha_eval import timestamp

MAX_ROWS = 10000
MAX_BYTES = 12 * 1024 * 1024


def _time(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value):
        raise ValueError("Expected an explicit UTC RFC3339 timestamp")
    return timestamp(value)


def _check_keys(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        raise ValueError("Unexpected or missing evaluation fields")


def _ident(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 200 or value != value.strip():
        raise ValueError("Invalid evaluation identifier")
    return value


def _prob(value):
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError("Expected binary probability in [0,1]")
    return float(value)


def _snapshot(item, expected, freeze, max_age, candidate=False):
    if item is None:
        return None
    keys = "contract_id probability observed_at recorded_at"
    if candidate:
        keys += " latest_input_available_at"
    _check_keys(item, keys)
    if item["contract_id"] != expected:
        raise ValueError("Snapshot must match the registered exact contract and Yes side")
    observed, recorded = map(_time, (item["observed_at"], item["recorded_at"]))
    if not freeze - max_age <= observed <= recorded <= freeze:
        raise ValueError("Snapshot is stale, late or chronologically invalid")
    if candidate and _time(item["latest_input_available_at"]) > observed:
        raise ValueError("Evidence was not available at forecast time")
    return _prob(item["probability"])


def _bins(rows, position):
    bins = [[] for _ in range(5)]
    for row in rows:
        p = row[position]
        bins[min(int(5*p), 4)].append((row[0], p))
    return [
        {"interval": [i/5, (i+1)/5], "n": len(b),
         "average_prediction": round(math.fsum(p for _, p in b)/len(b), 6),
         "observed_rate": round(math.fsum(y for y, _ in b)/len(b), 6)}
        for i, b in enumerate(bins) if b
    ]


def _scores(rows):
    if not rows:
        return None
    c, m = [math.fsum((row[i] - row[0])**2 for row in rows)/len(rows) for i in (1, 2)]
    return {"candidate": round(c, 8), "market": round(m, 8),
            "always_50": .25, "candidate_minus_market": round(c-m, 8)}


def _cluster_ci(rows):
    groups = {}
    for y, p, market, group in rows:
        groups.setdefault(group, []).append((p-y)**2 - (market-y)**2)
    # Dependent contracts must have been preregistered in the same cluster.
    if len(groups) < 30:
        return None
    rng = Random(8678)
    blocks = [(math.fsum(groups[k]), len(groups[k])) for k in sorted(groups)]
    draws = []
    for _ in range(800):
        sampled = rng.choices(blocks, k=len(blocks))
        draws.append(math.fsum(x for x, _ in sampled)/sum(n for _, n in sampled))
    draws.sort()
    return [round(draws[20], 8), round(draws[779], 8)]


def evaluate(manifest, records, *, as_of):
    """Raw metrics only. Manifest timestamps/digest are not third-party attestation."""
    _check_keys(manifest, "registered_at kind max_snapshot_age_seconds events")
    if manifest["kind"] not in ("synthetic", "authorized_history"):
        raise ValueError("Evaluation input provenance must be explicit")
    now, registered = _time(as_of), _time(manifest["registered_at"])
    age = manifest["max_snapshot_age_seconds"]
    if type(age) is not int or not 1 <= age <= 3600:
        raise ValueError("Snapshot maximum age must be 1–3600 seconds")
    max_age = timedelta(seconds=age)
    events = manifest["events"]
    if not isinstance(events, list) or not 1 <= len(events) <= MAX_ROWS:
        raise ValueError("Expected one to 10000 preregistered events")
    registry, contracts = {}, set()
    for event in events:
        _check_keys(event, "event_id contract_id cluster_id freeze_at")
        eid, contract, cluster = map(_ident, (event["event_id"], event["contract_id"], event["cluster_id"]))
        freeze = _time(event["freeze_at"])
        if eid in registry or contract in contracts or not registered < freeze:
            raise ValueError("Duplicate contract/event or post-hoc registration")
        registry[eid] = (contract, cluster, freeze)
        contracts.add(contract)
    rows, paired, assessed = {}, [], []
    for row in records:
        _check_keys(row, "event_id candidate market resolution")
        eid = _ident(row["event_id"])
        if eid not in registry or eid in rows:
            raise ValueError("Unknown or duplicate event, cannot alter eligible cohort")
        rows[eid] = row
    if rows.keys() != registry.keys():
        raise ValueError("Missing registered event records; include nulls instead")
    counts = dict(registered=len(registry), not_yet_frozen=0, unresolved_as_of=0,
                  resolved_as_of=0, candidate_issued=0, market_issued=0, jointly_scored=0)
    for eid in sorted(registry):
        row = rows[eid]
        contract, cluster, freeze = registry[eid]
        c = _snapshot(row["candidate"], contract, freeze, max_age, candidate=True)
        m = _snapshot(row["market"], contract, freeze, max_age)
        resolution = row["resolution"]
        y = None
        if resolution is not None:
            _check_keys(resolution, "contract_id outcome resolved_at recorded_at")
            observed, recorded = map(_time, (resolution["resolved_at"], resolution["recorded_at"]))
            outcome = resolution["outcome"]
            if (resolution["contract_id"] != contract or type(outcome) is not int or outcome not in (0, 1)
                    or not freeze < observed <= recorded):
                raise ValueError("Invalid or leaked settlement")
            if recorded <= now:
                y = outcome
        if freeze > now:
            counts["not_yet_frozen"] += 1
            continue
        if y is None:
            counts["unresolved_as_of"] += 1
            continue
        counts["resolved_as_of"] += 1
        counts["candidate_issued"] += c is not None
        counts["market_issued"] += m is not None
        if m is not None:
            assessed.append((y, m if c is None else c, m, cluster))
            if c is not None:
                paired.append((y, c, m, cluster))
    counts["jointly_scored"] = len(paired)
    return {
        "provenance": manifest["kind"],
        "synthetic_not_real_performance": manifest["kind"] == "synthetic",
        "counts": counts,
        "paired_brier": _scores(paired),
        "paired_calibration": {"candidate": _bins(paired, 1), "market": _bins(paired, 2)},
        "market_fallback_brier": _scores(assessed),
        "market_fallback_paired_delta_cluster_ci": _cluster_ci(assessed),
        "full_resolved_market_coverage": bool(assessed) and len(assessed) == counts["resolved_as_of"],
        "limitations": [
            "Market-fallback scores substitute the contemporaneous market for abstentions, not invented probabilities.",
            "Paired-only scores do not establish superiority on the complete cohort.",
            "Snapshot timestamps, unrelated clusters, legal data rights and freeze provenance need independent verification.",
        ],
    }


def _read(path):
    with Path(path).open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Evaluation input exceeds 12 MiB")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    parser.add_argument("records")
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--as-of", required=True)
    args = parser.parse_args()
    try:
        data = _read(args.manifest)
        if sha256(data).hexdigest() != args.manifest_sha256:
            raise ValueError("Manifest digest does not match independently frozen value")
        rows = (json.loads(line) for line in _read(args.records).splitlines() if line.strip())
        report = evaluate(json.loads(data), rows, as_of=args.as_of)
        report["manifest_sha256"] = args.manifest_sha256
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(report, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
