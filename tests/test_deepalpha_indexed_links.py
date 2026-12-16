from desktop.deepalpha_indexed_links import canonical_polymarket_link, indexed_candidates

def row(path, **extra):
    return {"url":"https://polymarket.com"+path,**extra}

def test_canonical_nested_child_and_host_allowlist():
    source="https://www.polymarket.com/ru/event/fed-june/fed-cut-25?ref=user#part"
    assert canonical_polymarket_link(source)=={
      "url":"https://polymarket.com/event/fed-june/fed-cut-25","label":"fed cut 25","kind":"outcome",
      "event_slug":"fed-june","market_slug":"fed-cut-25"}
    for value in ["http://polymarket.com/event/a","https://polymarket.com:443/event/a",
      "https://polymarket.com.evil.net/event/a","https://polymarket.com@evil.net/event/a",
      "https://evil@polymarket.com/event/a","https://polymarket.com/event/foo%2fbar",
      "https://polymarket.com/event/a//","https://polymarket.com/profile/a",
      "https://polymarket.com/event/a/../b","https://polymarket.com/event/a\\b"]:
        assert canonical_polymarket_link(value) is None, value

def test_ranks_child_and_keeps_distinct_same_title_markets():
    rows=[row("/event/fed-decision-june-2027",title="private search title"),
          row("/event/fed-decision-june-2027/fed-rate-cut-25",title="duplicate"),
          row("/event/fed-decision-june-2027/fed-rate-cut-50",title="duplicate"),
          row("/event/fed-decision-july-2027/fed-rate-cut-25",title="duplicate"),
          row("/event/championsleague-june-2027")]
    found=indexed_candidates("June 2027 Federal Reserve rate cut",rows)
    assert len(found)==3
    assert [x["kind"] for x in found]==["outcome","outcome","event"]
    assert {x["market_slug"] for x in found[:2]}=={"fed-rate-cut-25","fed-rate-cut-50"}
    assert all("title" not in x for x in found)
    assert [x["market_slug"] for x in indexed_candidates("June 2027 Federal Reserve rate cut 25",rows)]==["fed-rate-cut-25"]

def test_alias_and_exact_date_rank_without_substitution():
    rows=[row("/event/bitcoin-december-22-2027"),
          row("/event/bitcoin-2027-12-23"),
          row("/event/eth-2027-12-22"),
          row("/event/bitcoin-2027-12-22")]
    found=indexed_candidates("биткоин 22 декабря 2027",rows)
    assert {c["event_slug"] for c in found}=={"bitcoin-december-22-2027","bitcoin-2027-12-22"}
    assert indexed_candidates("биткоин 31 февраля 2027",rows)==[]

def test_exact_requested_child_must_be_present_and_never_falls_back_to_parent():
    query="https://polymarket.com/event/fed-june/fed-cut-25?x=y"
    rows=[row("/event/fed-june"),row("/event/fed-june/fed-cut-50")]
    assert indexed_candidates(query,rows)==[]
    assert [r["market_slug"] for r in indexed_candidates(query,rows+[row("/event/fed-june/fed-cut-25")])]==["fed-cut-25"]

def test_unrelated_generic_and_unsafe_rows_fail_closed():
    rows=[row("/market/ethereum"),row("/event/bitcoin"),
          {"url":"https://malicious.org/event/fed-rate-cut", "title":"Fed rate cut"}]
    for query in ["   ","polymarket","рынки","выборы","sports markets","fed rate cut",
                  "https://malicious.org/event/bitcoin"]:
        assert indexed_candidates(query,rows)==[],query
    assert indexed_candidates("btc",rows,limit=False)==[]
    assert [v["label"] for v in indexed_candidates("eth",rows,limit=1)]==["ethereum"]


def test_indexed_query_selector_retains_exact_contract_not_price_side_or_tracking():
    from desktop.deepalpha_indexed_links import canonical_polymarket_link
    a=canonical_polymarket_link("https://polymarket.com/event/epl-season?marketSlug=top-two-arsenal&outcomeIndex=0&ref=abc")
    assert a["kind"]=="outcome" and a["market_slug"]=="top-two-arsenal"
    assert a["url"]=="https://polymarket.com/event/epl-season?marketSlug=top-two-arsenal"
    assert canonical_polymarket_link("https://polymarket.com/event/epl-season/top-two-arsenal?marketSlug=other") is None
    assert canonical_polymarket_link("https://polymarket.com/event/epl-season?marketSlug=a&marketSlug=b") is None


def test_compact_sports_slug_matches_two_teams_and_fixture_date():
    from desktop.deepalpha_indexed_links import indexed_candidates
    link="https://polymarket.com/event/epl-liv-ars-2026-11-01-exact-score/epl-liv-ars-2026-11-01-exact-score-5-0"
    assert [x["url"] for x in indexed_candidates("Арсенал против Ливерпуля 2026-11-01",[{"url":link}])]==[link]
    assert indexed_candidates("Арсенал против Ливерпуля 2026-11-02",[{"url":link}])==[]


def test_duplicate_path_and_selector_are_one_contract_but_siblings_are_not():
    links=["https://polymarket.com/event/arsenal-liverpool?marketSlug=arsenal-win",
           "https://polymarket.com/event/arsenal-liverpool/arsenal-win",
           "https://polymarket.com/event/arsenal-liverpool/arsenal-qualify"]
    got=indexed_candidates("Arsenal Liverpool",[{"url":url} for url in links])
    assert len(got)==2
    assert {g["market_slug"] for g in got}=={"arsenal-win","arsenal-qualify"}
