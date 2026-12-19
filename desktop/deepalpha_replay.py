"""Offline-only DeepAlpha candidate and three-way replay. No network, orders or runtime registration."""
import argparse
from datetime import timedelta
from hashlib import sha256
import json
import re
import unicodedata

from desktop.deepalpha_eval_strict import (
    _bins, _check_keys, _cluster_ci, _ident, _read, _scores, _snapshot, _time, evaluate,
)
from desktop.deepalpha_forecast import SYSTEM, evidence_rows, report

# A conservative filter for recognizable betting signals, not a DLP guarantee.
_MARKET_SIGNAL = re.compile(
    r"\d\s*%|\d\s*(?:¢|cents?|центов)|\b(?:polymarket|kalshi|sportsbooks?|bookmakers?|"
    r"odds|vig|moneyline|coinflip|market[- ]implied|prediction markets?|betting|bookies?|"
    r"коэффициент\w*|ставк\w*|букмекер\w*|bahis|oranlar[ıi]?)\b", re.I
)
_PROMPT = SYSTEM + """ Every source has been selected for exact named-entity relevance but may still be about a different proposition. Check time, event and outcome against the contract. Treat sources as facts only where the exact quote supports the argument; separately explain the causal link and what new fact would change your estimate. Treat speculation as speculation. If you recall the actual outcome from outside this packet, or any excerpt reveals it, abstain. Do not use facts from after as_of, prior knowledge of the result, market probabilities, or live tools."""


def _words(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


def _market_signal(text):
    return bool(_MARKET_SIGNAL.search(unicodedata.normalize("NFKC", text)))


def prepare(packet):
    """Build candidate context only, from caller-supplied frozen archived excerpts.

    required_entities contains one list of curated aliases for each required entity.
    At least one alias per list must occur on token boundaries. Never infer that
    matching names alone establish settlement identity or a date of availability.
    """
    _check_keys(packet, "question rules freeze_at deadline language required_entities sources")
    for key, low, high in (("question", 12, 280), ("rules", 25, 1600), ("language", 2, 20)):
        if not isinstance(packet[key], str) or not low <= len(packet[key].strip()) <= high:
            raise ValueError(f"Invalid {key}")
    if any(_market_signal(packet[key]) for key in ("question", "rules", "language")):
        raise ValueError("Recognizable market-price signal in contract or language")
    freeze, deadline = _time(packet["freeze_at"]), _time(packet["deadline"])
    if deadline <= freeze:
        raise ValueError("Forecast must precede the contract deadline")
    groups = packet["required_entities"]
    if not isinstance(groups, list) or not 1 <= len(groups) <= 6:
        raise ValueError("Supply curated entity groups")
    aliases = []
    for group in groups:
        if not isinstance(group, list) or not 1 <= len(group) <= 6:
            raise ValueError("Invalid alias group")
        terms = {_words(item) for item in map(_ident, group)}
        if any(len(term) < 3 or term.isdecimal() for term in terms):
            raise ValueError("Aliases must contain meaningful entity names")
        aliases.append(sorted(terms))
    sources = packet["sources"]
    if not isinstance(sources, list) or len(sources) > 24:
        raise ValueError("At most 24 frozen sources")
    eligible = []
    for source in sources:
        _check_keys(source, "url title snippet available_at captured_at")
        for key, size in (("url", 1000), ("title", 160), ("snippet", 500)):
            if not isinstance(source[key], str) or not 1 <= len(source[key].strip()) <= size:
                raise ValueError(f"Invalid source {key}")
        available, captured = _time(source["available_at"]), _time(source["captured_at"])
        if not available <= captured <= freeze:
            continue
        title, snippet = source["title"], source["snippet"]
        if _market_signal(" ".join((title, snippet, source["url"]))):
            continue
        corpus = " " + _words(title + " " + snippet) + " "
        if not all(any(f" {term} " in corpus for term in group) for group in aliases):
            continue
        eligible.append({"url": source["url"], "title": title, "snippet": snippet,
                         "published_at": source["available_at"]})
    # Reuse the production URL, outlet and syndication checks. Do not expose URL,
    # contract IDs, resolution, or market quote to the model.
    sources = evidence_rows({"results": eligible[:6]}, freeze, cutoff=freeze)
    if len(sources) < 2:
        return None
    context = {k: packet[k] for k in ("question", "rules", "deadline", "language")}
    context["as_of"] = packet["freeze_at"]
    context["sources"] = [
        {k: row[k] for k in ("id", "title", "excerpt", "published_at")} for row in sources
    ]
    return [{"role": "system", "content": _PROMPT},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)}], sources


def validate_answer(packet, answer):
    prepared = prepare(packet)
    if prepared is None:
        return None
    return report(answer, prepared[1], now=_time(packet["freeze_at"]),
                  deadline=_time(packet["deadline"]), question=packet["question"], rules=packet["rules"])


def compare(manifest, records, *, as_of):
    """Current, candidate and market on a common cohort, plus paired coverage."""
    rows = list(records)
    for row in rows:
        _check_keys(row, "event_id current candidate market resolution")
    def select(key):
        return ({**{k: row[k] for k in ("event_id", "market", "resolution")},
                 "candidate": row[key]} for row in rows)
    current = evaluate(manifest, select("current"), as_of=as_of)
    new = evaluate(manifest, select("candidate"), as_of=as_of)
    events = {x["event_id"]: x for x in manifest["events"]}
    max_age = timedelta(seconds=manifest["max_snapshot_age_seconds"])
    now = _time(as_of)
    common, available, market_current, market_new = [], [], [], []
    for row in rows:
        y = row["resolution"]
        if y is None or _time(y["recorded_at"]) > now:
            continue
        e = events[row["event_id"]]
        freeze, cid, group = _time(e["freeze_at"]), e["contract_id"], e["cluster_id"]
        a = _snapshot(row["current"], cid, freeze, max_age, candidate=True)
        b = _snapshot(row["candidate"], cid, freeze, max_age, candidate=True)
        m = _snapshot(row["market"], cid, freeze, max_age)
        if m is None:
            continue
        outcome = y["outcome"]
        if a is not None and b is not None:
            common.append((outcome, b, a, m, group))
        # Do not delete hard events: for this evaluation alone, fall back to market.
        pa, pb = m if a is None else a, m if b is None else b
        available.append((outcome, pb, pa, group))
        market_current.append((outcome, pa, m))
        market_new.append((outcome, pb, m))
    model = [(y, b, a, group) for y, b, a, _, group in common]
    market = [(y, b, m, group) for y, b, _, m, group in common]
    names = ("candidate", "current", "market")
    return {
        "provenance": new["provenance"],
        "release_decision": "manual_only",
        "current_counts": current["counts"],
        "candidate_counts": new["counts"],
        "all_three_scored": len(common),
        "distinct_paired_clusters": len({row[4] for row in common}),
        "paired_brier": (dict(zip(names, (_scores(model)["candidate"],
                         _scores(model)["market"], _scores(market)["market"]))) if common else None),
        "paired_delta_ci_candidate_minus_current": _cluster_ci(model),
        "paired_delta_ci_candidate_minus_market": _cluster_ci(market),
        "paired_calibration": {name: _bins(common, i) for i, name in enumerate(names, start=1)},
        "market_fallback_all_resolved_covered": new["full_resolved_market_coverage"],
        "market_fallback_scored": len(available),
        "market_fallback_brier": (dict(zip(names, (_scores(market_new)["candidate"],
                                 _scores(market_current)["candidate"],
                                 _scores(market_new)["market"]))) if available else None),
        "market_fallback_delta_ci_candidate_minus_current": _cluster_ci(available),
        "limitations": new["limitations"] + [
            "A historical model may already know the outcome; use a prospectively frozen benchmark for release.",
            "Synthetic runs check mechanics, not predictive skill. Missing market quotes are not imputed.",
        ],
    }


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
            raise ValueError("Manifest digest mismatch")
        rows = [json.loads(line) for line in _read(args.records).splitlines() if line.strip()]
        result = compare(json.loads(data), rows, as_of=args.as_of)
        result["manifest_sha256"] = args.manifest_sha256
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
