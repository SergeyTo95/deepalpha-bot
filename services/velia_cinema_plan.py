"""Cinema plan normalization and production stages.

Stage dependency design adapted from Wind Comic's lib/pipeline-stages.ts
(MIT; Copyright (c) 2026 ChrisChen667788). See docs/cinema/WIND_COMIC_LICENSE.
PenShot handoff follows its documented asset_plan/route_plan contract.
No media/network calls are made by this module.
"""
import hashlib
import json
import math
import re

MAX_SHOTS = 60
MAX_ASSETS = 120
MAX_SCRIPT = 24000
ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
STAGES = ("script", "assets", "storyboard", "final")


class CinemaError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def text(value, maximum, required=False):
    if not isinstance(value, str):
        raise CinemaError("cinema_invalid_text")
    value = value.strip()
    if len(value) > maximum or (required and not value):
        raise CinemaError("cinema_invalid_text")
    return value


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise CinemaError("cinema_invalid_id")
    return value


def object_value(value):
    if not isinstance(value, dict):
        raise CinemaError("cinema_invalid_plan")
    return value


def array(value, maximum):
    if not isinstance(value, list) or len(value) > maximum:
        raise CinemaError("cinema_invalid_plan")
    return value


def normalize_penshot(output):
    """Accept the SDK result envelope, not remote URLs or executable instructions.

    Preserve source duration and order. Explicitly request 5s per shot on the
    current Studio Lite profile, without promising equal source/film duration.
    """
    output = object_value(output)
    if output.get("success") is not True:
        raise CinemaError("cinema_penshot_incomplete")
    data = object_value(output.get("data"))
    instructions = object_value(data.get("instructions"))
    raw_assets = object_value(data.get("asset_plan") or instructions.get("asset_plan") or {})
    assets = []
    seen = set()
    for item in array(raw_assets.get("assets", []), MAX_ASSETS):
        item = object_value(item)
        asset_id = identifier(item.get("asset_id"))
        if asset_id in seen:
            raise CinemaError("cinema_duplicate_asset")
        seen.add(asset_id)
        consistency = object_value(item.get("consistency") or {})
        assets.append({
            "id": asset_id,
            "prompt": text(item.get("image_prompt", ""), 4000, True),
            "negative_prompt": text(item.get("negative_prompt", ""), 2000),
            "view": text(consistency.get("preferred_view", ""), 120),
        })
    route = object_value(instructions.get("route_plan") or {})
    packages = array(route.get("adapted_packages", []), MAX_SHOTS)
    fragments = array(instructions.get("fragments", []), MAX_SHOTS)
    if not fragments:
        raise CinemaError("cinema_empty_storyboard")
    by_id = {}
    for pkg in packages:
        pkg = object_value(pkg)
        key = identifier(pkg.get("fragment_id"))
        if key in by_id:
            raise CinemaError("cinema_duplicate_shot")
        by_id[key] = pkg
    shots = []
    shot_ids = set()
    for frag in fragments:
        frag = object_value(frag)
        key = identifier(frag.get("fragment_id"))
        if key in shot_ids:
            raise CinemaError("cinema_duplicate_shot")
        shot_ids.add(key)
        pkg = by_id.get(key, {})
        duration = frag.get("duration")
        if type(duration) not in (int, float) or not math.isfinite(duration) or not 0 < duration <= 600:
            raise CinemaError("cinema_invalid_duration")
        refs = []
        first = None
        for ref in array(pkg.get("references", []), 20):
            ref = object_value(ref)
            asset_id = identifier(ref.get("asset_id"))
            if asset_id not in seen:
                raise CinemaError("cinema_unknown_asset")
            if asset_id not in refs:
                refs.append(asset_id)
            if ref.get("as_first_frame") is True:
                if first is not None and first != asset_id:
                    raise CinemaError("cinema_multiple_first_frames")
                first = asset_id
        audio = object_value(frag.get("audio") or {})
        shots.append({
            "id": key, "order": len(shots) + 1,
            "prompt": text(pkg.get("prompt") or frag.get("prompt", ""), 4000, True),
            "negative_prompt": text(frag.get("negative_prompt", ""), 2000),
            "audio_prompt": text(audio.get("prompt", ""), 2000),
            "source_duration_seconds": duration, "render_duration_seconds": 5,
            "asset_ids": refs, "first_frame_asset_id": first,
        })
    if set(by_id) - shot_ids:
        raise CinemaError("cinema_unknown_shot")
    plan = {"assets": assets, "shots": shots}
    if len(json.dumps(plan, ensure_ascii=False).encode()) > 400000:
        raise CinemaError("cinema_plan_too_large", 413)
    return plan


def stages(script, plan, renders):
    # Unlike Wind Comic's timestamp heuristic, exact revisions invalidate media.
    has_plan = bool(plan and plan.get("shots"))
    count = len(plan.get("shots", [])) if has_plan else 0
    ready = sum(1 for x in renders.values() if x.get("status") == "completed")
    return {
        "script": "ready" if script else "empty",
        "assets": "planned" if has_plan and plan.get("assets") else "empty",
        "storyboard": "planned" if has_plan else "empty",
        "final": "clips_ready" if count and ready == count else "empty",
        "completed_clips": ready, "total_clips": count,
        "export_ready": False,  # no final MP4 has been assembled
    }


def render_key(project_id, revision, shot_id, session_id, reference_id):
    raw = json.dumps([project_id, revision, shot_id, session_id, reference_id], separators=(",", ":"))
    return "cinema-" + hashlib.sha256(raw.encode()).hexdigest()


def shot_spec(plan, shot_id, reference_id=None):
    shot = next((s for s in plan.get("shots", []) if s["id"] == shot_id), None)
    if shot is None:
        raise CinemaError("cinema_shot_not_found", 404)
    if shot["first_frame_asset_id"] and not reference_id:
        raise CinemaError("cinema_first_frame_required", 409)
    if reference_id:
        identifier(reference_id)
    return {"prompt": shot["prompt"], "duration_seconds": 5,
            "reference_asset_ids": [reference_id] if reference_id else []}
