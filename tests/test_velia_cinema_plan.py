import copy
import pytest

from services.velia_cinema_plan import (
    CinemaError, normalize_penshot, stages, shot_spec, render_key,
)
from services.velia_cinema_service import authorized, _check_revision


def source():
    return {"success": True, "data": {
        "asset_plan": {"assets": [{"asset_id": "hero", "image_prompt": "consistent protagonist",
            "negative_prompt": "blur", "consistency": {"preferred_view": "front"}}]},
        "instructions": {
            "fragments": [{"fragment_id": "s1", "prompt": "arrival", "duration": 3.5,
                           "audio": {"prompt": "rain"}},
                          {"fragment_id": "s2", "prompt": "departure", "duration": 7}],
            "route_plan": {"adapted_packages": [{"fragment_id": "s1", "prompt": "hero arrives",
                    "references": [{"asset_id": "hero", "as_first_frame": True}]}]}
        }}}


def test_penshot_order_and_duration():
    plan = normalize_penshot(source())
    assert [x["id"] for x in plan["shots"]] == ["s1", "s2"]
    assert plan["shots"][0]["source_duration_seconds"] == 3.5
    assert plan["shots"][1]["render_duration_seconds"] == 5
    assert plan["shots"][0]["audio_prompt"] == "rain"
    assert plan["shots"][0]["first_frame_asset_id"] == "hero"


def test_reference_is_required():
    plan = normalize_penshot(source())
    with pytest.raises(CinemaError, match="cinema_first_frame_required"):
        shot_spec(plan, "s1")
    assert shot_spec(plan, "s1", "owned-ref")["reference_asset_ids"] == ["owned-ref"]
    assert shot_spec(plan, "s2")["reference_asset_ids"] == []


def test_remote_url_is_not_a_reference():
    plan = normalize_penshot(source())
    with pytest.raises(CinemaError, match="cinema_invalid_id"):
        shot_spec(plan, "s1", "https://example.com/file.png")


def test_unknown_asset_rejected():
    payload = source()
    payload["data"]["instructions"]["route_plan"]["adapted_packages"][0]["references"][0]["asset_id"] = "missing"
    with pytest.raises(CinemaError, match="cinema_unknown_asset"):
        normalize_penshot(payload)


def test_duplicate_shot_rejected():
    payload = source()
    payload["data"]["instructions"]["fragments"].append(copy.deepcopy(payload["data"]["instructions"]["fragments"][0]))
    with pytest.raises(CinemaError, match="cinema_duplicate_shot"):
        normalize_penshot(payload)


def test_unfinished_plan_rejected():
    payload = source()
    payload["success"] = False
    with pytest.raises(CinemaError, match="cinema_penshot_incomplete"):
        normalize_penshot(payload)


def test_production_stages_never_claim_final_export():
    plan = normalize_penshot(source())
    state = stages("script", plan, {"s1": {"status": "completed"}, "s2": {"status": "completed"}})
    assert state["final"] == "clips_ready"
    assert state["export_ready"] is False
    assert stages("revised", {}, {})["storyboard"] == "empty"


def test_key_deterministic_revision_bound():
    args = ("film", 2, "s1", "session", "ref")
    assert render_key(*args) == render_key(*args)
    assert render_key(*args) != render_key("film", 3, "s1", "session", "ref")
    assert render_key(*args) != render_key("film", 2, "s1", "session", "other")


def test_owner_gate_and_revision(monkeypatch):
    monkeypatch.setenv("ADMIN_ID", "123")
    monkeypatch.delenv("VELIA_CINEMA_ENABLED", raising=False)
    assert not authorized(123)
    monkeypatch.setenv("VELIA_CINEMA_ENABLED", "true")
    assert authorized(123)
    assert not authorized(124)
    with pytest.raises(CinemaError, match="cinema_revision_conflict"):
        _check_revision({"revision": 2}, 1)
