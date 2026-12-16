"""Offline-only chronological Venn–Abers pilot on authorized or synthetic records."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
import json
import math

from desktop.deepalpha_eval_strict import _read, _time, evaluate

MIN_CAL = 60
MIN_CLASS = 15
MIN_HOLDOUT = 30
MIN_HOLDOUT_SCORED = 20


def venn_abers(training, scores):
    """Optional package; input probabilities are ordered [No, Yes]."""
    import numpy as np
    from venn_abers import VennAbers

    def matrix(numbers):
        return np.asarray([[1 - p, p] for p in numbers], dtype=float)

    model = VennAbers()
    model.fit(matrix(p for p, _ in training), np.asarray([y for _, y in training], dtype=int))
    probabilities, endpoints = model.predict_proba(matrix(scores))
    if probabilities.shape != (len(scores), 2) or endpoints.shape != (len(scores), 2):
        raise ValueError("Unexpected Venn–Abers output shape")
    return [(float(p[1]), float(bounds[0]), float(bounds[1])) for p, bounds in zip(probabilities, endpoints)]


def _metrics(rows, column):
    def logloss(y, p):
        return -math.log(max(1e-15, p if y else 1-p))
    n = len(rows)
    return {"brier": round(math.fsum((r[column]-r[0])**2 for r in rows)/n, 8),
            "log_loss": round(math.fsum(logloss(r[0], r[column]) for r in rows)/n, 8)}


def pilot(plan, records, *, as_of, adapter=venn_abers):
    if not isinstance(plan, dict) or set(plan) != {"cutoff", "manifest", "model_version"}:
        raise ValueError("Expected a preregistered manifest, cutoff and model version")
    version = plan["model_version"]
    if not isinstance(version, str) or not version.strip() or len(version) > 120:
        raise ValueError("Missing immutable candidate model version")
    manifest = plan["manifest"]
    if not isinstance(manifest, dict):
        raise ValueError("Expected strict cohort manifest")
    cutoff, now = _time(plan["cutoff"]), _time(as_of)
    # Validate all provided records including raw snapshots against the frozen cohort.
    records = list(records)
    evaluate(manifest, records, as_of=as_of)
    if not _time(manifest["registered_at"]) < cutoff < now:
        raise ValueError("Invalid chronological calibration cutoff")
    by_id = {r["event_id"]: r for r in records}
    hold = [e for e in manifest["events"] if _time(e["freeze_at"]) >= cutoff]
    held_groups = {e["cluster_id"] for e in hold}
    train, overlap, late, abstained = [], 0, 0, 0
    for event in sorted(manifest["events"], key=lambda e: (e["freeze_at"], e["event_id"])):
        if _time(event["freeze_at"]) >= cutoff:
            continue
        row = by_id[event["event_id"]]
        if event["cluster_id"] in held_groups:
            overlap += 1
            continue
        if row["resolution"] is None or _time(row["resolution"]["recorded_at"]) >= cutoff:
            late += 1
            continue
        if row["candidate"] is None:
            abstained += 1
            continue
        train.append((row["candidate"]["probability"], row["resolution"]["outcome"]))

    raw_rows = [by_id[e["event_id"]] for e in hold]
    hold_manifest = {**manifest, "events": hold}
    classes = [sum(y == label for _, y in train) for label in (0, 1)]
    result = {
        "mode": "offline_only", "model_version": version, "provenance": manifest["kind"],
        "synthetic_not_real_performance": manifest["kind"] == "synthetic",
        "counts": {"train": len(train), "train_no": classes[0], "train_yes": classes[1],
                   "train_shared_cluster_excluded": overlap, "train_unavailable_label": late,
                   "train_candidate_abstained": abstained, "holdout_registered": len(hold)},
        "limitation": "Venn–Abers bounds are not confidence intervals or guarantees under temporal drift.",
    }
    if not hold:
        return {**result, "status": "insufficient_evidence"}
    raw_report = evaluate(hold_manifest, raw_rows, as_of=as_of)
    result["counts"].update(raw_report["counts"])
    if (len(train) < MIN_CAL or min(classes) < MIN_CLASS or len({p for p, _ in train}) < 2
            or raw_report["counts"]["resolved_as_of"] < MIN_HOLDOUT
            or raw_report["counts"]["candidate_issued"] < MIN_HOLDOUT_SCORED):
        return {**result, "status": "insufficient_evidence"}
    calibrated = deepcopy(raw_rows)
    available = [(r, c) for r, c, e in zip(raw_rows, calibrated, hold)
                 if r["candidate"] is not None and _time(e["freeze_at"]) <= now]
    outputs = list(adapter(tuple(train), tuple(r["candidate"]["probability"] for r, _ in available)))
    if len(outputs) != len(available):
        raise ValueError("Calibrator returned an incorrect row count")
    matched, widths = [], []
    for (raw, changed), (p, p0, p1) in zip(available, outputs):
        if not 0 <= p0 <= p <= p1 <= 1:
            raise ValueError("Invalid Venn–Abers probability or bounds")
        changed["candidate"]["probability"] = p
        settled = raw["resolution"]
        if settled is not None and _time(settled["recorded_at"]) <= now:
            matched.append((settled["outcome"], raw["candidate"]["probability"], p))
            widths.append(p1-p0)
    return {
        **result, "status": "evaluated", "matched_raw_vs_calibrated": len(matched),
        "mean_venn_bound_width": round(math.fsum(widths)/len(widths), 8),
        "raw_on_matched": _metrics(matched, 1),
        "calibrated_on_matched": _metrics(matched, 2),
        "strict_raw": raw_report,
        "strict_calibrated": evaluate(hold_manifest, calibrated, as_of=as_of),
    }


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("plan")
    cli.add_argument("records")
    cli.add_argument("--plan-sha256", required=True)
    cli.add_argument("--as-of", required=True)
    args = cli.parse_args()
    try:
        raw = _read(args.plan)
        if sha256(raw).hexdigest() != args.plan_sha256:
            raise ValueError("Plan digest does not match preregistered value")
        records = (json.loads(line) for line in _read(args.records).splitlines() if line.strip())
        result = pilot(json.loads(raw), records, as_of=args.as_of)
        result["plan_sha256"] = args.plan_sha256
    except (ImportError, ValueError, OSError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
