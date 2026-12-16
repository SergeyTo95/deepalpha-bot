"""Explicit on-demand official announcements. These items are discovery leads."""
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import re
from threading import Lock
import time
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

SOURCES = {
    "fed": {"label": "Federal Reserve", "url": "https://www.federalreserve.gov/feeds/press_all.xml",
            "host": "www.federalreserve.gov", "prefixes": ("/newsevents/pressreleases/",)},
    "ecb": {"label": "European Central Bank", "url": "https://www.ecb.europa.eu/rss/press.html",
            "host": "www.ecb.europa.eu", "prefixes": ("/press/pr/date/", "/press/key/date/", "/press/inter/date/",
                                                "/press/press_conference/monetary-policy-statement/")},
}
TTL_SECONDS = 600
RETRY_SECONDS = 90
MAX_BYTES = 384 * 1024
MAX_LEADS = 8
ATOM = "{http://www.w3.org/2005/Atom}"
NOTE = "Official headlines are leads, not verified evidence. The linked article was not read."


@dataclass
class _Entry:
    snapshot: dict | None = None
    retry_at: float = 0.0
    busy: bool = False


_ENTRIES = {key: _Entry() for key in SOURCES}
_LOCK = Lock()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _download(url):
    start = time.monotonic()
    blocks, size = [], 0
    request = Request(url, headers={"Accept": "application/rss+xml, application/atom+xml, text/xml, application/xml, */*;q=0.1",
                                    "Accept-Encoding": "identity", "User-Agent": "VELIA-DeepAlpha-Official-Feed/1.0"})
    with build_opener(_NoRedirect).open(request, timeout=3) as r:
        if r.status != 200 or r.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError("bad official feed response")
        raw_length = r.headers.get("Content-Length")
        if raw_length and int(raw_length) > MAX_BYTES:
            raise ValueError("oversized official feed response")
        while True:
            chunk = r.read1(8192)
            if time.monotonic() - start > 6:
                raise ValueError("official feed response exceeded time limit")
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError("official feed response exceeded byte limit")
            blocks.append(chunk)
    return b"".join(blocks)


def _link(source, value):
    value = value.strip() if isinstance(value, str) else ""
    if value.startswith("/") and not value.startswith("//"):
        value = "https://" + source["host"] + value
    if not value or len(value) > 700 or any(ord(c) < 32 or c.isspace() or c == "\\" for c in value):
        return None
    parts = urlsplit(value)
    if parts.scheme != "https" or parts.netloc != source["host"]:
        return None
    # ECB feeds sometimes emit a double slash immediately after the verified host.
    path = "/" + parts.path.lstrip("/")
    if not path.startswith(source["prefixes"]) or "%" in path or any(seg in {".",".."} for seg in path.split("/")):
        return None
    return urlunsplit(("https", source["host"], path, "", ""))


def _date(value):
    if not value or len(value) > 100:
        return None
    try:
        try:
            stamp = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return None
        return stamp.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, AttributeError):
        return None


def parse_feed(source_key, raw):
    """Parse bounded UTF-8 RSS/Atom without entities or external resource resolution."""
    source = SOURCES[source_key]
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES or b"\x00" in raw:
        raise ValueError("invalid official feed payload")
    xml = raw.decode("utf-8-sig")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.IGNORECASE):
        raise ValueError("feed declarations are forbidden")
    root = ET.fromstring(xml)
    if root.tag == "rss" and root.find("channel") is not None:
        entries = root.find("channel").iterfind("item")
        ns = ""
    elif root.tag == ATOM + "feed":
        entries = root.iterfind(ATOM + "entry")
        ns = ATOM
    else:
        raise ValueError("unsupported official feed format")
    leads, seen = [], set()
    for idx, item in enumerate(entries):
        if idx >= 50 or len(leads) >= MAX_LEADS:
            break
        raw_title = item.findtext(ns+"title") or ""
        title = " ".join(raw_title.split())[:240]
        if ns:
            link = next((n.get("href") for n in item.iterfind(ns+"link")
                         if n.get("rel","alternate")=="alternate" and n.get("href")), None)
        else:
            link = item.findtext("link")
        try:
            url = _link(source, link)
        except ValueError:
            continue
        if not title or not url or url in seen:
            continue
        seen.add(url)
        published = item.findtext(ns+"published") if ns else item.findtext("pubDate")
        updated = item.findtext(ns+"updated") if ns else None
        leads.append({"title": title, "url": url, "published_at": _date(published),
                      "updated_at": _date(updated)})
    return leads


def official_feed(source):
    """One fetch on explicit request (unless cached), then results safe to render as text."""
    if type(source) is not str or source not in SOURCES:
        raise ValueError("unknown official source")
    entry = _ENTRIES[source]
    with _LOCK:
        if entry.busy or time.monotonic() < entry.retry_at:
            return (deepcopy(entry.snapshot) if entry.snapshot is not None
                    else {"source": source, "status": "busy", "retrieved_at": None,
                          "leads": [], "note": NOTE})
        entry.busy = True
    try:
        leads = parse_feed(source, _download(SOURCES[source]["url"]))
        snapshot = {"source": source, "status": "available" if leads else "empty",
                    "retrieved_at": _now(), "leads": leads, "note": NOTE}
        ttl = TTL_SECONDS
    except (ValueError, ET.ParseError, OSError, HTTPException):
        snapshot = {"source": source, "status": "unavailable", "retrieved_at": None,
                    "leads": [], "note": NOTE}
        ttl = RETRY_SECONDS
    except BaseException:
        with _LOCK:
            entry.busy = False
        raise
    with _LOCK:
        entry.snapshot = snapshot
        entry.retry_at = time.monotonic() + ttl
        entry.busy = False
    return deepcopy(snapshot)
