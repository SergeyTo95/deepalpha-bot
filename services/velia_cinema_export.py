"""Bounded CPU assembly, independent of GPU and text model providers."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from services.velia_cinema_plan import CinemaError, identifier

MAX_CLIPS = 12
MAX_INPUT = 120 * 1024 * 1024
MAX_OUTPUT = 32 * 1024 * 1024
EXPORT_SIZES = {'480p': (864,480), '1080p': (1920,1080), '4k': (3840,2160)}


def export_size(value):
    if not isinstance(value,str) or value not in EXPORT_SIZES:
        raise CinemaError('cinema_export_resolution_invalid',400)
    return EXPORT_SIZES[value]


def enabled():
    return (os.getenv("VELIA_CINEMA_EXPORT_ENABLED", "").lower() in ("1", "true", "yes")
            and bool(shutil.which("ffmpeg")) and bool(shutil.which("ffprobe")))


def _run(args, timeout=45):
    try:
        return subprocess.run(args, check=True, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout).stdout
    except (subprocess.SubprocessError, OSError) as exc:
        raise CinemaError("cinema_export_encoding_failed", 422) from exc


def _probe(path):
    return json.loads(_run(["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
                           "-f", "mov", "-show_streams", "-show_format", "-of", "json", str(path)], 15))


def _ffmpeg(*args, timeout=60):
    return _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                 "-filter_threads", "2", "-filter_complex_threads", "2", *map(str,args)], timeout)


def assemble(clips, target, *, music=None, dialogue=None, resolution='480p'):
    """Local input files only. Preserve scene sound, optionally mix supplied audio.
    All clips are normalized to 24fps, 5 seconds, H.264/AAC. Lanczos upscale is not neural restoration.
    No AI speech synthesis, external URLs or generated ffmpeg arguments.
    """
    if not 1 <= len(clips) <= MAX_CLIPS:
        raise CinemaError("cinema_export_clip_limit", 413)
    width,height=export_size(resolution)
    if resolution=='4k' and len(clips)>3:
        raise CinemaError('cinema_4k_clip_limit',413)
    if resolution=='1080p' and len(clips)>6:
        raise CinemaError('cinema_hd_clip_limit',413)
    target = Path(target)
    files = [Path(p) for p in clips] + [Path(p) for p in (music, dialogue) if p is not None]
    if any(not p.is_file() for p in files) or sum(p.stat().st_size for p in files) > MAX_INPUT:
        raise CinemaError("cinema_export_input_limit", 413)
    with tempfile.TemporaryDirectory(prefix="velia-assemble-") as tmp:
        root = Path(tmp)
        entries = []
        for i, clip in enumerate(clips):
            # Copy to a controlled path; no playlist/protocol interpretation of user paths.
            local = root / f"input{i}.mp4"
            shutil.copyfile(clip, local)
            info = _probe(local)
            streams = info.get("streams", [])
            video = next((s for s in streams if s.get("codec_type") == "video"), None)
            if not video or not 1 <= int(video.get("width",0)) <= 4096 or not 1 <= int(video.get("height",0)) <= 4096:
                raise CinemaError("cinema_export_invalid_clip")
            duration = float(info.get("format",{}).get("duration",0))
            if not 4.5 <= duration <= 5.5:
                raise CinemaError("cinema_export_clip_duration")
            has_audio = any(s.get("codec_type") == "audio" for s in streams)
            out = root / f"scene{i:02}.mp4"
            extra = [] if has_audio else ["-f","lavfi","-i","anullsrc=r=48000:cl=stereo"]
            _ffmpeg("-protocol_whitelist","file,pipe","-f","mov","-i",local,*extra,
                "-map","0:v:0","-map","0:a:0" if has_audio else "1:a:0",
                "-vf",f"scale={width}:{height}:flags=lanczos:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24,tpad=stop_mode=clone:stop_duration=1",
                "-af","aresample=48000,apad","-t","5","-c:v","libx264","-preset","veryfast","-crf","23",
                "-threads","2","-maxrate","3500k","-bufsize","3500k","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-ac","2","-ar","48000",out,timeout=90)
            entries.append("file '"+out.name+"'")
        listing=root/"list.txt";listing.write_text("\n".join(entries)+"\n",encoding="utf-8")
        joined=root/"joined.mp4"
        _ffmpeg("-f","concat","-safe","1","-protocol_whitelist","file,pipe","-i",listing,"-c","copy",joined)
        duration=5*len(clips)
        inputs=["-i",joined]; tracks=["[0:a]volume=1[a0]"]; labels=["[a0]"]
        for j,(audio,gain) in enumerate(((music,0.22),(dialogue,0.85)),1):
            if audio is None:continue
            local=root/f"audio{j}.wav";shutil.copyfile(audio,local)
            # Explicitly restrict supplemental audio to local WAV.
            index=len(labels)
            inputs.extend(["-protocol_whitelist","file,pipe","-f","wav","-i",local])
            tracks.append(f"[{index}:a]aresample=48000,apad,volume={gain}[a{index}]")
            labels.append(f"[a{index}]")
        if len(labels)>1:
            filt=";".join(tracks+["".join(labels)+f"amix=inputs={len(labels)}:duration=first:normalize=0,alimiter=limit=0.95[a]"])
            _ffmpeg(*inputs,"-filter_complex",filt,"-map","0:v:0","-map","[a]","-t",duration,
                    "-c:v","copy","-c:a","aac","-b:a","160k","-movflags","+faststart",target)
        else:
            _ffmpeg("-i",joined,"-c","copy","-movflags","+faststart",target)
        result=_probe(target)
        if abs(float(result["format"]["duration"])-duration)>0.5 or not 0<target.stat().st_size<=MAX_OUTPUT:
            raise CinemaError("cinema_export_invalid_output",422)
        if {s.get("codec_type") for s in result["streams"]}!={"video","audio"}:
            raise CinemaError("cinema_export_invalid_output",422)
        video=next(s for s in result["streams"] if s["codec_type"]=="video")
        if (video.get("width"),video.get("height"))!=(width,height):
            raise CinemaError("cinema_export_invalid_output",422)
        _ffmpeg("-xerror","-threads","2","-i",target,"-f","null","-",timeout=90)
    return target


def export_project(user_id, project_id, payload):
    """Owner-scoped export from actual completed Studio generation IDs, never URLs."""
    from services import velia_cinema_service as store
    from services.velia_studio_recovery_service import generation_for_client_request
    from services.velia_videos_service import get_video_content
    from services.velia_music_service import get_music_content
    if not store.authorized(user_id) or not enabled():
        raise CinemaError("cinema_export_disabled",404)
    if payload.get("confirm") is not True:
        raise CinemaError("cinema_export_confirmation_required")
    resolution=payload.get("resolution","480p")
    export_size(resolution)
    if resolution!="480p" and os.getenv("VELIA_CINEMA_HD_ENABLED","").lower() not in ("1","true","yes"):
        raise CinemaError("cinema_hd_disabled",404)
    project=store.refresh_project(user_id,project_id)
    store._check_revision(project,payload.get("revision"))
    shots=project.get("plan",{}).get("shots",[])
    if not 1<=len(shots)<=MAX_CLIPS:
        raise CinemaError("cinema_export_clip_limit",413)
    if resolution=="4k" and len(shots)>3 or resolution=="1080p" and len(shots)>6:
        raise CinemaError("cinema_hd_clip_limit",413)
    with tempfile.TemporaryDirectory(prefix="velia-export-") as tmp:
        root=Path(tmp); paths=[]; size=0
        def save(content,path,mime):
            nonlocal size
            if not content or content.get("mime_type")!=mime:
                raise CinemaError("cinema_export_media_unavailable",409)
            raw=content["bytes"];size+=len(raw)
            if size>MAX_INPUT:raise CinemaError("cinema_export_input_limit",413)
            path.write_bytes(raw);return path
        for i,shot in enumerate(shots):
            r=project["renders"].get(shot["id"],{})
            if r.get("status")!="completed":
                raise CinemaError("cinema_export_clips_not_ready",409)
            generation=generation_for_client_request(int(user_id),r["session_id"],r["request_id"])
            if not generation or generation.get("status")!="completed" or generation.get("type")!="video":
                raise CinemaError("cinema_export_clips_not_ready",409)
            media=generation.get("media") or {}
            paths.append(save(get_video_content(identifier(media.get("id")),int(user_id)),root/f"shot{i}.mp4","video/mp4"))
        music_id=payload.get("music_id")
        music=save(get_music_content(identifier(music_id),int(user_id)),root/"music.wav","audio/wav") if music_id else None
        # One export per service process; concurrent requests fail rather than queue.
        if not _EXPORT_LOCK.acquire(blocking=False):
            raise CinemaError("cinema_export_busy",429)
        try:
            dialogue=None
            if payload.get("include_dialogue") is True and any(s.get("dialogue") for s in shots):
                from services.velia_cinema_cast import dialogue_track
                dialogue=dialogue_track(user_id,project,root/"dialogue.wav")
            target=assemble(paths,root/"film.mp4",music=music,dialogue=dialogue,resolution=resolution)
            store._check_revision(store.get_project(user_id,project_id),project["revision"])
            return target.read_bytes()
        finally:
            _EXPORT_LOCK.release()


import threading
_EXPORT_LOCK=threading.Lock()
