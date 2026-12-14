import base64
import io
import unittest
import wave
from services import agentix_voice_contract as voice


def wav(seconds=1,rate=16000,channels=1,width=2):
    buffer=io.BytesIO()
    with wave.open(buffer,'wb') as out:
        out.setnchannels(channels);out.setsampwidth(width);out.setframerate(rate)
        out.writeframes(b'\0'*(seconds*rate*channels*width))
    return buffer.getvalue()


def encoded(raw):return base64.b64encode(raw).decode('ascii')


class ContractTests(unittest.TestCase):
    def test_valid_wav_and_metadata_only(self):
        data,meta=voice.normalize('transcribe',{'audio_base64':encoded(wav()),'language':'ru'})
        self.assertEqual(meta['duration_ms'],1000)
        self.assertEqual(set(meta),{'digest','duration_ms','language'})
        self.assertEqual(base64.b64decode(data['audio_base64']),wav())

    def test_trailing_metadata_removed(self):
        raw=wav()+b'private trailing data'
        data,meta=voice.normalize('transcribe',{'audio_base64':encoded(raw)})
        self.assertEqual(base64.b64decode(data['audio_base64']),wav())

    def test_invalid_audio_and_limits(self):
        for raw in (b'bad',wav()[:-4],wav(seconds=16),wav(rate=4000),wav(channels=2),wav(width=1),wav(seconds=40)):
            with self.subTest(length=len(raw)),self.assertRaises(voice.VoiceError):
                voice.normalize('transcribe',{'audio_base64':encoded(raw)})

    def test_no_urls_or_extra_options(self):
        for data in ({'audio_base64':'https://example.org/audio.wav'}, {'audio_base64':encoded(wav()),'url':'https://example.org'}, {'audio_base64':encoded(wav()),'language':'ru-RU'}):
            with self.assertRaises(voice.VoiceError):voice.normalize('transcribe',data)

    def test_velvet_only(self):
        data,meta=voice.normalize('speech',{'input':' Привет ','voice':'velia-velvet','language':'ru'})
        self.assertEqual(data['input'],'Привет')
        self.assertEqual(meta['characters'],6)
        self.assertNotIn('input',meta)
        for extra in ({'voice':'other'},{'reference_audio':'abc'},{'input':'x'*241},{'language':'unknown'},{'input':'\ud800'}):
            with self.assertRaises(voice.VoiceError):voice.normalize('speech',{'input':'Hello','voice':'velia-velvet',**extra})

    def test_transcription_result(self):
        result,meta=voice.validate_result('transcribe',{'text':' Hello ','internal':'secret'})
        self.assertEqual(result,{'text':'Hello'});self.assertEqual(meta,{'characters':5})
        for value in ({'text':''},{'text':None},{'text':'x'*12001}):
            with self.assertRaises(voice.VoiceError):voice.validate_result('transcribe',value)

    def test_speech_result_validation(self):
        result,meta=voice.validate_result('speech',{'voice':'velia-velvet','format':'wav','audio_base64':encoded(wav(channels=2)),'internal':'secret'})
        self.assertEqual(meta,{'duration_ms':1000});self.assertNotIn('internal',result)
        for extra in ({'voice':'other'},{'format':'mp3'},{'audio_base64':encoded(wav(seconds=41))}):
            with self.assertRaises(voice.VoiceError):voice.validate_result('speech',{'voice':'velia-velvet','format':'wav','audio_base64':encoded(wav()),**extra})


if __name__=='__main__':unittest.main()
