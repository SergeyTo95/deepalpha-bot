"""Offline evaluation on authorized, time-frozen event forecasts (stdlib only)."""
import argparse
from datetime import datetime, timezone
import json
import math
from random import Random


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Expected RFC3339 UTC time")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Explicit timezone required")
    return stamp.astimezone(timezone.utc)


def normalized(row):
    if not isinstance(row, dict) or set(row) != {
        "event_id", "forecast_at", "resolved_at", "outcome", "candidate", "reference",
    }:
        raise ValueError("Invalid evaluation row keys")
    event = row["event_id"]
    if not isinstance(event, str) or not 0 < len(event.strip()) <= 200:
        raise ValueError("Invalid event id")
    forecast, resolved = map(timestamp, (row["forecast_at"], row["resolved_at"]))
    if forecast >= resolved:
        raise ValueError("Forecast must be frozen before resolution")
    if type(row["outcome"]) is not int or row["outcome"] not in (0, 1):
        raise ValueError("Outcome must be 0 or 1")
    for key in ("candidate", "reference"):
        number = row[key]
        if number is not None and (type(number) not in (int, float) or not math.isfinite(number) or not 0 <= number <= 1):
            raise ValueError("Forecast must be a probability from 0 to 1 or null")
    return event.strip(), forecast, resolved, row["outcome"], row["candidate"], row["reference"]


def evaluate(rows, cutoff, as_of):
    """Compare models only on common support; lower scores and delta are better."""
    cutoff, as_of = map(timestamp, (cutoff, as_of))
    if cutoff >= as_of:
        raise ValueError("Invalid holdout window")
    seen, eligible, counts, pairs = set(), 0, [0, 0], []
    for row in rows:
        event, frozen, resolved, outcome, candidate, reference = normalized(row)
        if event in seen:
            raise ValueError("Duplicate event; select one forecast snapshot first")
        seen.add(event)
        if len(seen) > 10000:
            raise ValueError("Evaluation limited to 10000 event rows")
        if frozen < cutoff or resolved > as_of:
            continue
        eligible += 1
        counts[0] += candidate is not None
        counts[1] += reference is not None
        if candidate is not None and reference is not None:
            pairs.append((outcome, candidate, reference))
    output = {"holdout_events": eligible, "jointly_scored":len(pairs), "candidate_issued":counts[0],
              "reference_issued":counts[1], "brier":None,"brier_delta_95pct_bootstrap":None,"reliability":[]}
    if not pairs:
        return output
    losses = [(float((a-y)**2),float((b-y)**2)) for y,a,b in pairs]
    n = len(losses)
    bc, br = [math.fsum(row[i] for row in losses)/n for i in range(2)]
    output["brier"] = {"candidate": round(bc,6), "reference": round(br,6), "always_50":0.25,
                       "candidate_minus_reference":round(bc-br,6)}
    diffs = [a-b for a,b in losses]
    if n >= 30:
        # Paired resampling, for independently resolved events only.
        rng = Random(4817)
        boot = sorted(math.fsum(rng.choices(diffs,k=n))/n for _ in range(800))
        output["brier_delta_95pct_bootstrap"] = [round(boot[20],6),round(boot[779],6)]
    bins = [[] for _ in range(5)]
    for y, prob, _ in pairs:
        bins[min(4,int(prob*5))].append((y,prob))
    for index, values in enumerate(bins):
        if values:
            output["reliability"].append({
                "interval":[index/5,(index+1)/5],"n":len(values),
                "average_prediction":round(math.fsum(p for _,p in values)/len(values),4),
                "observed_yes_rate":round(math.fsum(y for y,_ in values)/len(values),4),
            })
    return output


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("file", help="JSONL containing lawful evaluation records; never fetches data")
    cli.add_argument("--cutoff",required=True)
    cli.add_argument("--as-of", default=datetime.now(timezone.utc).isoformat())
    args=cli.parse_args()
    try:
        with open(args.file,encoding="utf-8") as stream:
            records = (json.loads(line) for line in stream if line.strip())
            result=evaluate(records,args.cutoff,args.as_of)
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
