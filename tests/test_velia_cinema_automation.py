import json
import shutil
import subprocess

import pytest

from services.velia_cinema_director import director_spec, parse_director, prompt_for
from services.velia_cinema_export import assemble, _probe
from services.velia_cinema_plan import CinemaError


def output():
    return {"script":"Сценарий", "assets":[{"id":"hero","prompt":"red coat","view":"front"}],
            "shots":[{"id":"s1","prompt":"hero walks","audio":"wind","dialogue":"Привет",
                       "asset_ids":["hero"],"first_frame_asset_id":"hero"}],
            "music_prompt":"orchestral ambient"}


def test_director_requires_explicit_confirmation():
    with pytest.raises(CinemaError):
        director_spec({"idea":"story","shots":6})
    with pytest.raises(CinemaError):
        director_spec({"idea":"story","shots":13,"confirm":True})
    spec=director_spec({"idea":"story","shots":6,"confirm":True})
    assert spec["shots"]==6
    assert "BRIEF_JSON" in prompt_for(spec)


def test_director_output_uses_validated_reference_contract():
    script,plan=parse_director(json.dumps(output()),1)
    assert script=="Сценарий"
    assert plan["source"]=="velia_director"
    assert plan["shots"][0]["first_frame_asset_id"]=="hero"
    assert plan["shots"][0]["render_duration_seconds"]==5
    assert plan["shots"][0]["dialogue"]=="Привет"
    assert plan["music_prompt"]=="orchestral ambient"


def test_invalid_director_output_is_not_committed():
    with pytest.raises(CinemaError):
        parse_director(json.dumps(output()),2)
    broken=output();broken["shots"][0]["asset_ids"]=[]
    with pytest.raises(CinemaError):
        parse_director(json.dumps(broken),1)
    broken=output();broken["shots"][0]["asset_ids"]=["missing"];broken["shots"][0]["first_frame_asset_id"]="missing"
    with pytest.raises(CinemaError):
        parse_director(json.dumps(broken),1)


def test_export_refuses_empty_clip_list(tmp_path):
    with pytest.raises(CinemaError):
        assemble([],tmp_path/"out.mp4")


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"),reason="FFmpeg required")
def test_real_cpu_assembly_with_music_and_silent_clip(tmp_path):
    def ff(*args):
        subprocess.run(["ffmpeg","-v","error","-y",*map(str,args)],check=True,timeout=30)
    a=tmp_path/"a.mp4";b=tmp_path/"b.mp4";music=tmp_path/"music.wav"
    ff("-f","lavfi","-i","color=c=red:s=160x90:r=24","-t",5,"-c:v","libx264","-threads",2,"-pix_fmt","yuv420p",a)
    ff("-f","lavfi","-i","color=c=blue:s=160x90:r=24","-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t",5,"-c:v","libx264","-threads",2,"-pix_fmt","yuv420p","-c:a","aac",b)
    ff("-f","lavfi","-i","sine=frequency=220:sample_rate=48000","-t",10,music)
    result=assemble([a,b],tmp_path/"film.mp4",music=music)
    probe=_probe(result)
    assert abs(float(probe["format"]["duration"])-10)<0.5
    assert {s["codec_type"] for s in probe["streams"]}=={"video","audio"}
    assert result.stat().st_size>1000
