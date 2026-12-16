from desktop.deepalpha_forecast import evidence_rows

BASE="The electoral commission published the verified regional turnout figures on Tuesday following a lengthy independent review of the disputed registration files."

def row(host, snippet, title="Election commission publishes regional turnout figures"):
    return {"url":"https://"+host+"/story","title":title,"snippet":snippet}

def test_literal_excerpt_a_subset_is_one_source():
    subset="published the verified regional turnout figures on Tuesday following a lengthy independent review"
    other="After checking municipal registers, independent observers said late filings could still change the provincial totals."
    rows=evidence_rows({"results":[row("a.org",BASE),row("b.org",subset),row("c.org",other)]})
    assert [r["url"] for r in rows]==["https://a.org/story","https://c.org/story"]

def test_wire_attribution_requires_overlap_not_merely_a_mention():
    first="LONDON (Reuters) The commission published verified regional turnout figures Tuesday after reviewing disputed registration files."
    edited="By Reuters The electoral commission published verified regional turnout figures Tuesday after assessing disputed registration files."
    independent="Independent monitors told Reuters that different turnout records must be audited before final certification can occur."
    other="By Reuters Officials announced a reshuffle after negotiations over the city council investment and infrastructure program."
    rows=evidence_rows({"results":[row("a.org",first),row("b.org",edited),row("c.org",independent),
                                   row("d.org",other,"City council changes investment program")]})
    assert [r["url"] for r in rows]==["https://a.org/story","https://c.org/story","https://d.org/story"]

def test_conflicting_numbers_and_negation_are_not_collapsed():
    a=BASE+" It found a verified turnout of 43.5% this year."
    b=BASE+" It found a verified turnout of 45.3% this year."
    c=BASE+" It did not find a verified turnout of 43.5% this year."
    rows=evidence_rows({"results":[row("a.org",a),row("b.org",b),row("c.org",c)]})
    assert len(rows)==3
