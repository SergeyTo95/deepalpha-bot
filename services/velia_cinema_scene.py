"""Generate a distinct first frame for each shot using existing cast artwork."""
import hashlib
import os
import uuid
from datetime import datetime
from services.velia_cinema_plan import CinemaError, identifier
from services.velia_cinema_cast import _gate, _find, _write


def enabled():
    return os.getenv("VELIA_CINEMA_SCENE_FRAMES_ENABLED","").lower() in ("1","true","yes")


def scene_reference_ids(plan,shot,session):
    ids=shot.get("asset_ids",[])
    if not 1<=len(ids)<=3:
        raise CinemaError("cinema_scene_reference_count",422)
    result=[]
    for asset_id in ids:
        entry=plan.get("casting",{}).get(asset_id,{})
        if entry.get("status")!="ready" or entry.get("session_id")!=session:
            raise CinemaError("cinema_scene_cast_not_ready",409)
        result.append(identifier(entry.get("reference_id")))
    return result


def generate_scene_frame(user_id,project_id,shot_id,payload):
    store=_gate(user_id)
    if not enabled() or payload.get("confirm") is not True:
        raise CinemaError("cinema_scene_frames_disabled_or_unconfirmed",403)
    from services import velia_images_service as images
    from services.velia_media_worker_client import generate_image
    from services.velia_studio_service import get_session, _load_refs, create_reference_asset, studio_enabled
    if not studio_enabled() or not images._env_bool("VELYON_IMAGES_ENABLED",False):
        raise CinemaError("studio_disabled",503)
    session=identifier(payload.get("session_id"));shot_id=identifier(shot_id)
    owned=get_session(int(user_id),session)
    if not owned or owned.get("mode")!="video":
        raise CinemaError("cinema_video_session_required",404)
    revision=payload.get("revision")
    key="cinema-frame-"+hashlib.sha256(f"{project_id}:{revision}:{shot_id}".encode()).hexdigest()
    def claim(cur):
        p=store._select(cur,user_id,project_id,True);store._check_revision(p,revision)
        shot=_find(p["plan"].get("shots",[]),shot_id)
        if shot_id in p["renders"] or shot_id in p["plan"].get("scene_frames",{}):
            raise CinemaError("cinema_scene_already_requested",409)
        refs=scene_reference_ids(p["plan"],shot,session)
        p["plan"].setdefault("scene_frames",{})[shot_id]={"status":"running","session_id":session}
        _write(cur,p,user_id)
        return shot["prompt"],refs
    prompt,ids=store._operation(claim)
    reservation=None
    try:
        references=_load_refs(int(user_id),session,ids)
        images.ensure_velia_image_tables()
        error,reservation=images._reserve_capacity(int(user_id))
        if error:raise CinemaError(error,429)
        result=generate_image(prompt=("Create a cinematic still of this specific scene. Preserve the identities, costume and appearance of the supplied references. "+prompt)[:4000],request_id=key,references=references,size=(864,480))
        if (result["width"],result["height"])!=(864,480):
            raise CinemaError("cinema_scene_frame_size",502)
        # Persist generated image and consume the same daily quota as ordinary images.
        from db.database import get_connection
        image_id=str(uuid.uuid4());conn=get_connection();cur=conn.cursor()
        try:
            cur.execute("""INSERT INTO velia_generated_images(image_id,user_id,conversation_id,request_id,prompt,mime_type,width,height,image_bytes,external_request_id,estimated_cost_usd,created_at)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(image_id,int(user_id),"studio:"+session,key,prompt,"image/png",864,480,result["image_bytes"],result["external_request_id"],0.0,datetime.utcnow()))
            cur.execute("DELETE FROM velia_image_reservations WHERE reservation_id=%s",(reservation,))
            conn.commit()
        except Exception:
            conn.rollback();raise
        finally:
            cur.close();conn.close()
        reservation=None
        ref=create_reference_asset(int(user_id),session,filename=shot_id+".png",mime_type="image/png",content=result["image_bytes"])
        def finish(cur):
            p=store._select(cur,user_id,project_id,True);store._check_revision(p,revision)
            p["plan"]["scene_frames"][shot_id].update(status="ready",reference_id=identifier(ref.get("id")))
            _write(cur,p,user_id);return store._select(cur,user_id,project_id)
        return store._operation(finish)
    except Exception as exc:
        images._release_capacity_reservation(reservation)
        def fail(cur):
            p=store._select(cur,user_id,project_id,True)
            if p["revision"]==revision:
                p["plan"]["scene_frames"][shot_id]["status"]="error";_write(cur,p,user_id)
        store._operation(fail)
        if isinstance(exc,CinemaError):raise
        raise CinemaError("cinema_scene_generation_failed",502) from exc
