"""Revision-bound character art and dialogue, using only authorized Studio media."""
import base64
import hashlib
import io
import json
import os
import re
import wave

from services.velia_cinema_plan import CinemaError, identifier, text

RATE = 16000
FRAMES = RATE * 5
MAX_WAV = FRAMES * 2 + 4096
VOICE = re.compile(r"^[A-Za-z0-9:_-]{1,100}$")


def enabled():
    return os.getenv("VELIA_CINEMA_CAST_ENABLED", "").lower() in ("1","true","yes")


def _gate(user_id):
    from services import velia_cinema_service as store
    if not store.authorized(user_id) or not enabled():
        raise CinemaError("cinema_cast_disabled",404)
    return store


def _write(cur, project, user_id):
    cur.execute("UPDATE velia_cinema_projects SET plan_json=%s,updated_at=NOW() WHERE project_id=%s AND user_id=%s AND revision=%s",
                (json.dumps(project["plan"],ensure_ascii=False),project["id"],int(user_id),project["revision"]))


def _find(items, ident):
    item=next((a for a in items if a["id"]==ident),None)
    if item is None:
        raise CinemaError("cinema_cast_item_not_found",404)
    return item


def bound_reference(plan, shot_id, session_id):
    shot=_find(plan.get("shots",[]),shot_id)
    frame=plan.get("scene_frames",{}).get(shot_id,{})
    if frame.get("status")=="ready" and frame.get("session_id")==session_id:
        return identifier(frame.get("reference_id"))
    asset=shot.get("first_frame_asset_id")
    entry=plan.get("casting",{}).get(asset,{})
    if entry.get("status")=="ready" and entry.get("session_id")==session_id:
        return identifier(entry.get("reference_id"))
    return None


def generate_asset(user_id, project_id, asset_id, payload):
    store=_gate(user_id)
    if payload.get("confirm") is not True:
        raise CinemaError("cinema_cast_confirmation_required")
    from services import velia_images_service as images
    from services import velia_media_worker_runtime_patch as patch
    from services.velia_studio_service import get_session, create_reference_asset, studio_enabled
    # Fail closed: the installed image route must actually target our worker.
    if (not studio_enabled() or not images._env_bool("VELYON_IMAGES_ENABLED",False)
        or patch._provider() not in {"self_hosted","self-hosted","velia_worker","worker"}
        or images._submit_and_wait is not patch._image_submit_and_wait
        or images.generate_and_store_image is not patch._generate_and_store_image):
        raise CinemaError("cinema_self_hosted_image_required",503)
    session_id=identifier(payload.get("session_id"))
    session=get_session(int(user_id),session_id)
    if not session or session.get("mode")!="video":
        raise CinemaError("cinema_video_session_required",404)
    asset_id=identifier(asset_id)
    revision=payload.get("revision")
    request_id="cinema-cast-"+hashlib.sha256(f"{project_id}:{revision}:{asset_id}".encode()).hexdigest()
    def claim(cur):
        p=store._select(cur,user_id,project_id,True)
        store._check_revision(p,revision)
        asset=_find(p["plan"].get("assets",[]),asset_id)
        casting=p["plan"].setdefault("casting",{})
        if asset_id in casting:
            raise CinemaError("cinema_cast_already_requested",409)
        if any(entry.get("session_id") != session_id for entry in casting.values()):
            raise CinemaError("cinema_cast_session_conflict",409)
        casting[asset_id]={"status":"running","session_id":session_id,"request_id":request_id}
        _write(cur,p,user_id)
        return asset["prompt"]
    prompt=store._operation(claim)
    try:
        result=images.generate_and_store_image(user_id=int(user_id),conversation_id=f"studio:{session_id}",
            request_id=request_id,original_message=prompt,prompt=prompt)
        if not result.get("image_created"):
            raise CinemaError("cinema_cast_generation_failed",502)
        meta=images.image_metadata_for_request(request_id,int(user_id))
        content=images.get_image_content(meta["id"],int(user_id)) if meta else None
        if not content:raise CinemaError("cinema_cast_image_missing",502)
        ref=create_reference_asset(int(user_id),session_id,filename=asset_id+".png",
                                   mime_type=content["mime_type"],content=content["bytes"])
        def finish(cur):
            p=store._select(cur,user_id,project_id,True)
            store._check_revision(p,revision)
            entry=p["plan"]["casting"][asset_id]
            entry.update(status="ready",reference_id=identifier(ref.get("id")),image_id=identifier(meta.get("id")))
            _write(cur,p,user_id)
            return store._select(cur,user_id,project_id)
        return store._operation(finish)
    except Exception as exc:
        def fail(cur):
            p=store._select(cur,user_id,project_id,True)
            if p["revision"]==revision:
                p["plan"]["casting"][asset_id]["status"]="error"
                _write(cur,p,user_id)
        store._operation(fail)
        if isinstance(exc,CinemaError):raise
        raise CinemaError("cinema_cast_generation_failed",502) from exc


def cast_voice(user_id,project_id,asset_id,payload):
    store=_gate(user_id)
    voice=text(payload.get("voice",""),100,True)
    if not VOICE.fullmatch(voice):raise CinemaError("cinema_voice_invalid")
    def run(cur):
        p=store._select(cur,user_id,project_id,True);store._check_revision(p,payload.get("revision"))
        _find(p["plan"].get("assets",[]),identifier(asset_id))
        voices=p["plan"].setdefault("voices",{})
        old=voices.get(asset_id)
        if old and old!=voice and any(s.get("speaker_id")==asset_id and s["id"] in p["plan"].get("dialogue_audio",{}) for s in p["plan"]["shots"]):
            raise CinemaError("cinema_voice_already_recorded",409)
        voices[asset_id]=voice
        _write(cur,p,user_id);return store._select(cur,user_id,project_id)
    return store._operation(run)


def wav_frames(raw):
    if not isinstance(raw,bytes) or not 44<=len(raw)<=MAX_WAV:
        raise CinemaError("cinema_dialogue_audio_invalid",413)
    try:
        with wave.open(io.BytesIO(raw),"rb") as w:
            if (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getcomptype())!=(1,2,RATE,"NONE"):
                raise ValueError("format")
            n=w.getnframes()
            if not 1<=n<=FRAMES:raise ValueError("duration")
            pcm=w.readframes(n)
            if len(pcm)!=2*n:raise ValueError("truncated")
            return pcm
    except (wave.Error,EOFError,ValueError) as exc:
        raise CinemaError("cinema_dialogue_audio_invalid",422) from exc


def save_dialogue(user_id,project_id,shot_id,payload):
    store=_gate(user_id)
    encoded=text(payload.get("wav_base64",""),230000,True)
    try:raw=base64.b64decode(encoded,validate=True)
    except ValueError as exc:raise CinemaError("cinema_dialogue_audio_invalid") from exc
    pcm=wav_frames(raw)
    digest=hashlib.sha256(pcm).hexdigest()
    def run(cur):
        p=store._select(cur,user_id,project_id,True);store._check_revision(p,payload.get("revision"))
        shot=_find(p["plan"].get("shots",[]),identifier(shot_id))
        speaker=shot.get("speaker_id")
        voice=p["plan"].get("voices",{}).get(speaker)
        if not shot.get("dialogue") or not voice or payload.get("voice")!=voice:
            raise CinemaError("cinema_dialogue_voice_required",409)
        entries=p["plan"].setdefault("dialogue_audio",{})
        if shot_id in entries:
            if entries[shot_id]["sha256"]!=digest:raise CinemaError("cinema_dialogue_already_recorded",409)
            return p
        cur.execute("""CREATE TABLE IF NOT EXISTS velia_cinema_dialogue (
            project_id TEXT NOT NULL,user_id BIGINT NOT NULL,revision INTEGER NOT NULL,
            shot_id TEXT NOT NULL,pcm BYTEA NOT NULL,PRIMARY KEY(project_id,user_id,revision,shot_id))""")
        cur.execute("INSERT INTO velia_cinema_dialogue(project_id,user_id,revision,shot_id,pcm) VALUES(%s,%s,%s,%s,%s)",
                    (project_id,int(user_id),p["revision"],shot_id,pcm))
        entries[shot_id]={"voice":voice,"sha256":digest,"seconds":len(pcm)/(2*RATE)}
        _write(cur,p,user_id);return store._select(cur,user_id,project_id)
    return store._operation(run)


def dialogue_track(user_id,project,target):
    """Build a fixed five-second audio slot per shot, never cut off spoken words."""
    from services import velia_cinema_service as store
    shots=project["plan"].get("shots",[])
    entries=project["plan"].get("dialogue_audio",{})
    def run(cur):
        slots=[]
        for shot in shots:
            pcm=b""
            if shot.get("dialogue"):
                entry=entries.get(shot["id"])
                if not entry:raise CinemaError("cinema_dialogue_not_ready",409)
                cur.execute("SELECT pcm FROM velia_cinema_dialogue WHERE project_id=%s AND user_id=%s AND revision=%s AND shot_id=%s",
                            (project["id"],int(user_id),project["revision"],shot["id"]))
                row=cur.fetchone()
                if not row:raise CinemaError("cinema_dialogue_not_ready",409)
                pcm=bytes(row["pcm"] if isinstance(row,dict) else row[0])
                if len(pcm)>2*FRAMES or len(pcm)%2 or hashlib.sha256(pcm).hexdigest()!=entry["sha256"]:
                    raise CinemaError("cinema_dialogue_audio_invalid",422)
            slots.append(pcm+b"\0"*(2*FRAMES-len(pcm)))
        return slots
    slots=store._operation(run)
    with wave.open(str(target),"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(RATE)
        w.writeframes(b"".join(slots))
    return target

def asset_preview(user_id,project_id,asset_id):
    store=_gate(user_id)
    p=store.get_project(user_id,project_id)
    entry=p["plan"].get("casting",{}).get(identifier(asset_id),{})
    if entry.get("status")!="ready":
        raise CinemaError("cinema_cast_item_not_found",404)
    from services.velia_studio_service import reference_asset_metadata
    meta=reference_asset_metadata(identifier(entry.get("reference_id")),int(user_id))
    if not meta:raise CinemaError("cinema_cast_item_not_found",404)
    return meta
