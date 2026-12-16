from concurrent.futures import ThreadPoolExecutor
from threading import Event
import pytest
from services import velia_deepalpha_official_feed as f

FED = "https://www.federalreserve.gov/newsevents/pressreleases/test.htm"

def rss(*links):
    return ("<rss><channel>" + "".join(
        "<item><title> Sample   release </title><link>"+link+
        "</link><pubDate>Wed, 21 Oct 2026 09:28:00 GMT</pubDate></item>" for link in links
    ) + "</channel></rss>").encode()

def test_rss_filters_and_deduplicates_without_fetching_article():
    leads = f.parse_feed("fed", rss(FED,FED+"?utm=foo",FED+"#raw",
        "https://evil.test/newsevents/pressreleases/test.htm",
        "https://www.federalreserve.gov@evil.test/newsevents/pressreleases/test.htm",
        "https://www.federalreserve.gov/newsevents/pressreleases/%2e%2e/test.htm"))
    assert leads == [dict(title="Sample release",url=FED,published_at="2026-10-21T09:28:00+00:00",updated_at=None)]

def test_atom_keeps_updated_distinct_from_published():
    atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A</title><link href="https://www.ecb.europa.eu/press/pr/date/2026/x.html"/><updated>2026-02-04T02:34:00Z</updated></entry></feed>'
    result = f.parse_feed("ecb",atom)[0]
    assert result["published_at"] is None and result["updated_at"] == "2026-02-04T02:34:00+00:00"

@pytest.mark.parametrize("raw",[
    b'<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///tmp/local">]><rss><channel/></rss>',
    b"<rss><channel/></rss>\0", b"a"*(f.MAX_BYTES+1), b"<html/>",
])
def test_bad_documents_fail_closed(raw):
    with pytest.raises(ValueError):
        f.parse_feed("fed", raw)

def test_invalid_provider_rejected_before_network(monkeypatch):
    monkeypatch.setattr(f,"_download",lambda url:pytest.fail("network should not run"))
    with pytest.raises(ValueError):
        f.official_feed("https://anywhere.test/")

def test_cache_isolated_and_concurrent_requests_coalesce(monkeypatch):
    monkeypatch.setattr(f,"_ENTRIES",{key:f._Entry() for key in f.SOURCES})
    entered, release = Event(), Event()
    calls=[]
    def download(url):
        calls.append(url)
        entered.set()
        assert release.wait(3)
        return rss(FED)
    monkeypatch.setattr(f,"_download",download)
    with ThreadPoolExecutor() as pool:
        first=pool.submit(f.official_feed,"fed")
        assert entered.wait(2)
        assert f.official_feed("fed")["status"]=="busy"
        release.set()
        first.result()["leads"].clear()
    assert len(f.official_feed("fed")["leads"])==1
    assert calls==[f.SOURCES["fed"]["url"]]

def test_unavailable_uses_retry_cooldown(monkeypatch):
    monkeypatch.setattr(f,"_ENTRIES",{key:f._Entry() for key in f.SOURCES})
    calls=[]
    def failed(url):
        calls.append(url)
        raise OSError("offline")
    monkeypatch.setattr(f,"_download",failed)
    for _ in range(2):
        assert f.official_feed("ecb")["status"]=="unavailable"
    assert len(calls)==1

def test_ecb_absolute_double_slash_is_normalized_only_on_verified_host():
    raw = b"<rss><channel><item><title> An interview </title><link>https://www.ecb.europa.eu//press/inter/date/2026/test.html</link></item></channel></rss>"
    item = f.parse_feed("ecb",raw)[0]
    assert item["url"] == "https://www.ecb.europa.eu/press/inter/date/2026/test.html"
