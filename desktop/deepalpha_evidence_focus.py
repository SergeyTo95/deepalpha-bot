"""Bounded, on-demand evidence hints. No network, LLM, or dependencies."""
from dataclasses import dataclass
from datetime import date
import re
import unicodedata
from urllib.parse import urlsplit


@dataclass(frozen=True)
class EvidenceFocus:
    key: str
    suffix: str
    instruction: str
    domains: tuple[str, ...]
    recent_days: int
    signal: re.Pattern


def pattern(expr):
    return re.compile(expr, re.I)


FED = EvidenceFocus("fed", "FOMC Federal Reserve meeting official statement inflation employment",
    "Find the exact FOMC meeting. Separate the calendar from a decision, and dated releases from analyst expectations.",
    ("federalreserve.gov", "bls.gov", "bea.gov"), 120,
    pattern(r"\bfomc\b|federal reserve|inflation|employment|consumer price|фомк|фрс|инфляц"))
ECB = EvidenceFocus("ecb", "ECB Governing Council monetary policy decision statement inflation",
    "Find the exact ECB meeting. Separate Council decisions from estimates and the euro area from single-country data.",
    ("ecb.europa.eu", "ec.europa.eu"), 120,
    pattern(r"\becb\b|governing council|inflation|monetary policy|euro area|ецб|инфляц"))
SOCCER = EvidenceFocus("soccer", "official team news starting lineups injury suspension recent results",
    "Check competition, kickoff and the same fixture. Prefer confirmed lineups, absences and comparable recent results; "
    "distinguish a predicted lineup from a confirmed one, and regulation time from qualification.",
    ("uefa.com", "fifa.com", "premierleague.com", "arsenal.com", "liverpoolfc.com",
     "laliga.com", "bundesliga.com", "legaseriea.it", "ligue1.com"), 14,
    pattern(r"line.?up|injur|suspens|team news|starting xi|confirmed squad|состав|травм|дисквалификац|кадро|sakat"))
ELECTION = EvidenceFocus("election", "election authority official calendar polling field dates sample",
    "Check jurisdiction, office and exact round. An election authority can confirm the schedule or result, "
    "not a poll lead. For polls require field dates and comparability; never infer nationally from a local sample.",
    ("fec.gov", "archives.gov", "electoralcommission.org.uk", "elections.ca", "aec.gov.au"),
    120, pattern(r"election|poll|ballot|vote|выбор|голосова|seçim|oylama"))


def evidence_focus(question):
    q = unicodedata.normalize("NFKC", question).casefold()
    rate = re.search(r"interest rate|rate (?:cut|hike|decision|hold)|(?:cut|raise|hold) rates|(?:ставк|заседан|решени)|faiz", q)
    fed = re.search(r"(?<!\w)(?:fed|fomc|фомк|фрс|federal reserve|федрезерв\w*)(?!\w)", q)
    ecb = re.search(r"(?<!\w)(?:ecb|ецб|european central bank|европейск\w+ центральн\w+ банк\w*)(?!\w)", q)
    election = re.search(r"\b(?:elections?|runoff|presidential (?:nominee|primary)|ballot|выбор\w*|избирательн\w*|seçim\w*|élections?|elecciones)\b", q)
    soccer = re.search(r"\b(?:soccer|champions league|premier league|la liga|bundesliga|serie a|ligue 1|"
                       r"лига чемпионов|лиг[аи] европы|футбол\w*|futbol|uefa|fifa)\b", q)
    # Two recognized teams alone are enough only when the question links them as opponents.
    clubs = [bool(re.search(expr, q)) for expr in (r"\b(?:arsenal|арсенал\w*)\b",
        r"\b(?:liverpool|ливерпул\w*)\b", r"\b(?:chelsea|челси)\b", r"\b(?:manchester city|манчестер сити)\b",
        r"\b(?:barcelona|барселон\w*)\b", r"\b(?:real madrid|реал мадрид\w*)\b")]
    fixture = sum(clubs) >= 2 and re.search(r"\b(?:vs\.?|versus|против|v)\b|[-–—]", q)
    matches = [target for target, ok in ((FED,fed and rate), (ECB,ecb and rate),
               (SOCCER,soccer or fixture), (ELECTION,election)) if ok]
    return matches[0] if len(matches)==1 else None


def focused_query(question, focus):
    # Search provider caps at 50 words / 400 chars. Never drop part of the user question to add hints.
    if focus is None:
        return question
    combined = question + " " + focus.suffix
    return combined if len(combined)<=400 and len(combined.split())<=50 else question


def official_candidate(focus, url, title, excerpt, stamp, basis, now):
    if focus is None:
        return False
    link = urlsplit(url)
    host = (link.hostname or "").lower().rstrip(".")
    if (link.scheme != "https" or not any(host == d or host.endswith("."+d) for d in focus.domains)
            or not focus.signal.search(title+" "+excerpt)):
        return False
    # Old or undated pages from an authority never outrank recent reporting.
    return bool(stamp and basis=="metadata" and 0 <= (now.date()-date.fromisoformat(stamp)).days <= focus.recent_days)
