"""Offline football model qualification: no network, odds, market or trading APIs."""
import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import importlib.metadata
import io
import json
import math
import random
import re
import statistics

VERSION = "1.13.2"
FIELDS = ("league", "kickoff_at", "result_known_at", "home", "away", "home_goals_90", "away_goals_90")
MAX_BYTES = 2_000_000
MIN_TRAIN, MIN_TEST, MIN_WEEKS = 300, 200, 12


@dataclass(frozen=True)
class Match:
    league: str
    kickoff: datetime
    known: datetime
    home: str
    away: str
    hg: int
    ag: int

    @property
    def outcome(self):
        return 0 if self.hg > self.ag else 1 if self.hg == self.ag else 2


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError("Expected an explicit UTC timestamp YYYY-MM-DDThh:mm:ssZ.")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def name(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 100 or value != value.strip() or not value.isprintable():
        raise ValueError("Invalid league/team ID.")
    return value


def goals(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]|1[0-5]", value):
        raise ValueError("90-minute goals must be integers in 0–15.")
    return int(value)


def load(path):
    with open(path, "rb") as f:
        blob = f.read(MAX_BYTES + 1)
    if len(blob) > MAX_BYTES:
        raise ValueError("Input exceeds 2 MB.")
    reader = csv.DictReader(io.StringIO(blob.decode("utf-8-sig")), strict=True)
    if not reader.fieldnames or set(reader.fieldnames) != set(FIELDS) or len(reader.fieldnames) != len(FIELDS):
        raise ValueError("Required columns: " + ", ".join(FIELDS))
    matches, seen, team_slots, team_names = [], set(), set(), {}
    league = None
    for r in reader:
        if set(r) != set(FIELDS) or len(matches) >= 4000:
            raise ValueError("Malformed CSV row or more than 4,000 matches.")
        m = Match(name(r["league"]), timestamp(r["kickoff_at"]), timestamp(r["result_known_at"]),
                  name(r["home"]), name(r["away"]), goals(r["home_goals_90"]), goals(r["away_goals_90"]))
        league = m.league if league is None else league
        if (m.league != league or m.home.casefold() == m.away.casefold()
                or not timedelta(minutes=90) <= m.known - m.kickoff <= timedelta(days=7)):
            raise ValueError("Expected one league and completed full-time results with valid publication times.")
        key = (m.kickoff.date(), m.home, m.away)
        if key in seen or any((m.kickoff.date(), team) in team_slots for team in (m.home,m.away)):
            raise ValueError("Duplicate fixture or team appearing twice on one UTC date.")
        for team in (m.home,m.away):
            if team_names.setdefault(team.casefold(), team) != team:
                raise ValueError("Inconsistent capitalization for a team ID.")
        seen.add(key)
        team_slots.update((m.kickoff.date(), team) for team in (m.home, m.away))
        matches.append(m)
    if not matches:
        raise ValueError("No matches.")
    return sorted(matches, key=lambda m: m.kickoff)


def factory(train):
    if importlib.metadata.version("penaltyblog") != VERSION:
        raise RuntimeError(f"Install the audited optional penaltyblog=={VERSION} version.")
    from penaltyblog.models import DixonColesGoalModel
    model = DixonColesGoalModel([m.hg for m in train], [m.ag for m in train],
                              [m.home for m in train], [m.away for m in train])
    model.fit()
    def predict(m):
        return model.predict(m.home, m.away, max_goals=20).home_draw_away
    return predict


def score(probs, outcome):
    if (len(probs) != 3 or any(not math.isfinite(p) or not 0 <= p <= 1 for p in probs)
            or not math.isclose(sum(probs), 1, abs_tol=1e-8)):
        raise ValueError("Model produced invalid 1X2 probabilities.")
    return -math.log(max(probs[outcome], 1e-15)), sum((p - (i == outcome))**2 for i,p in enumerate(probs))


def qualification(matches, cutoff, *, synthetic=False, build_model=None):
    train = [m for m in matches if m.kickoff < cutoff and m.known < cutoff]
    test = [m for m in matches if m.kickoff >= cutoff]
    weeks = {(m.kickoff.date() - timedelta(days=m.kickoff.weekday())) for m in test}
    held_out_pre_cutoff = len(matches) - len(train) - len(test)
    summary = {"model": f"penaltyblog=={VERSION} DixonColesGoalModel", "train_matches": len(train),
               "test_matches": len(test), "test_weeks": len(weeks), "cutoff_utc": cutoff.isoformat(),
               "excluded_pre_cutoff_results_learned_late": held_out_pre_cutoff,
               "synthetic": synthetic, "production_allowed": False}
    if len(train) < MIN_TRAIN or len(test) < MIN_TEST or len(weeks) < MIN_WEEKS:
        return {**summary, "status": "insufficient_history"}
    known_teams = {team for m in train for team in (m.home, m.away)}
    unseen = sum(m.home not in known_teams or m.away not in known_teams for m in test)
    summary.update(model_covered_matches=len(test)-unseen, baseline_fallback_matches=unseen)
    # Same frozen training cutoff; Laplace-smoothed unconditional league 1X2 baseline.
    baseline = [(1 + sum(m.outcome == i for m in train)) / (len(train) + 3) for i in range(3)]
    model_fn = build_model or factory
    predict = model_fn(tuple(train))
    weekly = {}
    model_scores, base_scores = [], []
    for m in test:
        ref = score(baseline, m.outcome)
        est = (score(tuple(predict(m)), m.outcome)
               if m.home in known_teams and m.away in known_teams else ref)
        model_scores.append(est)
        base_scores.append(ref)
        week = m.kickoff.date() - timedelta(days=m.kickoff.weekday())
        weekly.setdefault(week, []).append(est[0]-ref[0])
    model_loss, model_brier = map(statistics.mean, zip(*model_scores))
    base_loss, base_brier = map(statistics.mean, zip(*base_scores))
    blocks = [(sum(values), len(values)) for _,values in sorted(weekly.items())]
    rng = random.Random(2601)
    replicates = []
    for _ in range(1500):
        samples = rng.choices(blocks, k=len(blocks))
        replicates.append(sum(s for s,_ in samples) / sum(n for _,n in samples))
    replicates.sort()
    ci = [replicates[37], replicates[1462]]
    beats = model_brier < base_brier and model_loss < base_loss and ci[1] < 0
    if synthetic:
        status = "synthetic_smoke_only"
    elif unseen:
        status = "coverage_partial_baseline_fallback"
    else:
        status = "passes_holdout_gate_review_required" if beats else "does_not_beat_baseline"
    return {**summary, "status": status, "model_log_loss": model_loss, "baseline_log_loss": base_loss,
            "model_brier": model_brier, "baseline_brier": base_brier,
            "log_loss_delta_week_block_interval_95": ci}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv")
    p.add_argument("--cutoff", required=True)
    p.add_argument("--source", required=True, help="Owner-supplied dataset ID and rights provenance; never fetched.")
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--confirm-data-rights", action="store_true")
    a=p.parse_args()
    if not a.confirm_data_rights and not a.synthetic:
        p.error("Confirm you have rights to use these match results.")
    if not a.source.strip() or not a.source.isprintable() or len(a.source)>200:
        p.error("Invalid source label.")
    try:
        result=qualification(load(a.csv), timestamp(a.cutoff), synthetic=a.synthetic)
    except (ValueError, RuntimeError, csv.Error, OSError, UnicodeError, ImportError) as e:
        p.exit(2, f"Football pilot failed closed: {e}\n")
    print(json.dumps({**result,"source_label":a.source}, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
