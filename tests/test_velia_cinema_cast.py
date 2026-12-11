import io
import wave

import pytest

from services.velia_cinema_cast import bound_reference, wav_frames, RATE, FRAMES
from services.velia_cinema_plan import CinemaError
from services.velia_cinema_director import parse_director
import json


def wav(n, rate=RATE, channels=1):
    out=io.BytesIO()
    with wave.open(out,"wb") as w:
        w.setnchannels(channels);w.setsampwidth(2);w.setframerate(rate)
        w.writeframes(b"\0"*(n*2*channels))
    return out.getvalue()


def test_wav_accepts_exact_five_second_pcm():
    assert len(wav_frames(wav(FRAMES)))==FRAMES*2


@pytest.mark.parametrize("data",[b"not wav",wav(FRAMES+1),wav(100,44100),wav(100,channels=2)])
def test_wav_rejects_invalid_or_long_dialogue(data):
    with pytest.raises(CinemaError):
        wav_frames(data)


def test_reference_reused_only_in_its_owned_video_session():
    plan={"shots":[{"id":"s1","first_frame_asset_id":"hero"},{"id":"s2","first_frame_asset_id":"hero"}],
          "casting":{"hero":{"status":"ready","session_id":"session-a","reference_id":"asset-1"}}}
    assert bound_reference(plan,"s1","session-a")==bound_reference(plan,"s2","session-a")=="asset-1"
    assert bound_reference(plan,"s1","session-b") is None
    plan["casting"]["hero"]["status"]="running"
    assert bound_reference(plan,"s1","session-a") is None


def test_director_rejects_unknown_speaker():
    raw={"script":"Story","assets":[{"id":"hero","prompt":"red coat"}],
         "shots":[{"id":"s1","prompt":"scene","dialogue":"Hi","speaker_id":"other","asset_ids":["hero"]}]}
    with pytest.raises(CinemaError):
        parse_director(json.dumps(raw),1)
    raw["shots"][0]["speaker_id"]="hero"
    _,plan=parse_director(json.dumps(raw),1)
    assert plan["shots"][0]["speaker_id"]=="hero"
