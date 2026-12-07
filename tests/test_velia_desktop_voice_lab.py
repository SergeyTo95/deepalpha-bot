import os
import unittest
from unittest.mock import patch
from desktop.voice_lab_routes import allowed, profile, payload, endpoint

class VoiceLabTest(unittest.TestCase):
    def test_access(self):
        with patch.dict(os.environ, {"VELIA_VOICE_LAB_TESTER_IDS": "100001,123,invalid"}, clear=True):
            self.assertTrue(allowed(100001))
            self.assertTrue(allowed(123))
            self.assertFalse(allowed(456))
            self.assertFalse(allowed(None))

    def test_profile_and_payload(self):
        p = profile({"name":"Velia","description":"Warm (natural) voice","text":"Привет","seed":42})
        q = payload(p)
        self.assertEqual(q["model"], "voxcpm2")
        self.assertEqual(q["seed"], 42)
        self.assertEqual(q["input"], "(Warm  natural  voice)Привет")
        self.assertEqual(q["inference_timesteps"], 10)

    def test_invalid_profile(self):
        for value in (True, -1, 3.5, 2147483648):
            with self.assertRaises(ValueError):
                profile({"name":"Velia","description":"Warm","text":"Hi","seed":value})

    def test_engine_configuration(self):
        with patch.dict(os.environ, {"VELIA_VOICE_LAB_TTS_URL":"http://voice.railway.internal:8080"}, clear=True):
            self.assertEqual(endpoint(), "http://voice.railway.internal:8080/v1/audio/speech")
        with patch.dict(os.environ, {"VELIA_VOICE_LAB_TTS_URL":"file:///tmp/voice"}, clear=True):
            self.assertEqual(endpoint(), "")

if __name__ == "__main__":
    unittest.main()
