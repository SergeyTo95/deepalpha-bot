from copy import deepcopy
from pathlib import Path
import json

import pytest

from desktop.deepalpha_journal import GENESIS, _read, _save_new, append, verify


EMPTY = {"version": 1, "head_sha256": GENESIS, "entries": []}


def authored():
    # Test-only synthetic fixture; never included in public data.
    return {"kind":"forecast","id":"fixture-only","created_at":"2026-10-01T00:00:00Z",
            "question":"Synthetic test only?","criteria":"Test all fields under a local fixture.",
            "resolve_not_before":"2026-10-02T00:00:00Z", "probability_bps":6000}


def settlement():
    return {"kind":"settlement","id":"fixture-only","created_at":"2026-10-02T00:00:00Z",
            "outcome":"yes","reason":"Synthetic local fixture."}


def test_empty_public_manifest():
    public = _read(Path(__file__).resolve().parents[1] / "desktop/web/deepalpha-journal.json")
    assert public == EMPTY
    assert verify(public)["forecasts"] == 0


def test_append_receipts_preserve_known_prefix():
    first = append(EMPTY, authored())
    second = append(first, settlement())
    assert verify(second, checkpoint=(1, first["head_sha256"]))["settlements"] == 1
    assert first["entries"] == second["entries"][:1]
    assert not EMPTY["entries"]
    rewritten = append(EMPTY, {**authored(), "probability_bps":5000})
    assert verify(rewritten)["entries"] == 1
    with pytest.raises(ValueError, match="checkpoint"):
        verify(rewritten, checkpoint=(1, first["head_sha256"]))
    with pytest.raises(ValueError, match="checkpoint"):
        verify(EMPTY, checkpoint=(1, first["head_sha256"]))


def test_public_schema_and_settlement_guards():
    first = append(EMPTY, authored())
    with pytest.raises(ValueError, match="cannot be edited"):
        append(first, authored())
    with pytest.raises(ValueError, match="premature"):
        append(first, {**settlement(), "created_at":"2026-10-01T00:00:01Z"})
    with pytest.raises(ValueError, match="fields"):
        append(EMPTY, {**authored(), "user_prompt":"must never be accepted"})
    with pytest.raises(ValueError, match="already resolved"):
        append(append(first, settlement()), settlement())


def test_digest_tampering_and_file_exclusivity(tmp_path):
    first = append(EMPTY, authored())
    altered = deepcopy(first)
    altered["entries"][0]["payload"]["criteria"] = "tampered"
    with pytest.raises(ValueError, match="digest"):
        verify(altered)
    target = tmp_path / "journal.json"
    _save_new(target, first)
    assert json.loads(target.read_bytes()) == first
    with pytest.raises(FileExistsError):
        _save_new(target, EMPTY)
    assert _read(target) == first
    target.write_text('{"entries":[],"entries":[]}')
    with pytest.raises(ValueError, match="Duplicate"):
        _read(target)
