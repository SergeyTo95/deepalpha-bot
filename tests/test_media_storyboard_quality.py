"""Focused storyboard contract and defect review tests, no inference calls."""
import json
import unittest
from unittest.mock import patch
from io import BytesIO
import base64
from uuid import uuid4
from PIL import Image
from desktop.media_pilot import prompt_spec, prompt_answer, quality_spec, quality_answer, PilotError, QUALITY_RESERVE

class StoryboardQualityTest(unittest.TestCase):
    def request(self, settings):
        return {"request_id":str(uuid4()),"model":"director","idea":"Original city story with a fictional heroine","settings":settings}
    def outline(self):
        return [{"seconds":40,"energy":["low","medium","high"]} for _ in range(7)]
    @patch("velia_free_models.cloud_text_allowed",return_value=True)
    def test_outline_seven_chapters(self,_):
        spec=prompt_spec(self.request({"shot_count":7,"outline":self.outline()}))
        self.assertTrue(spec["outline"])
        self.assertTrue(spec["clip_visual_only"])
        v={"title":"City Story","script":"A recurring character wears a silver coat and boots.","shots":[{"title":f"Chapter {i}","image_prompt":f"New location and concrete plot event {i}","video_prompt":"Transition to the next chapter."} for i in range(7)]}
        self.assertEqual(len(prompt_answer("director",json.dumps(v),clip_visual_only=True,outline=True)["shots"]),7)
        with self.assertRaises(PilotError):
            prompt_answer("director",json.dumps(v),clip_visual_only=True)
        with self.assertRaises(PilotError):
            prompt_spec(self.request({"shot_count":7,"outline":self.outline()[:-1]}))
    @patch("velia_free_models.cloud_text_allowed",return_value=True)
    def test_chapter_assignment(self,_):
        chapter={"index":2,"total":4,"continuity":"Previously in a forest.","assignment":"Find the old lighthouse and rescue a friend.","style":"Silver coat.","earlier":"Forest introduction"}
        settings={"shot_count":5,"clip":{"seconds":45,"energy":["low","medium","high"],"onsets":25},"chapter":chapter}
        spec=prompt_spec(self.request(settings))
        self.assertIn("assigned plot event",spec["messages"][0]["content"])
        self.assertEqual(json.loads(spec["messages"][1]["content"])["settings"]["chapter"],chapter)
        chapter["assignment"]="x"*551
        with self.assertRaises(PilotError):
            prompt_spec(self.request(settings))
    def test_standalone_defect_review(self):
        out=BytesIO(); Image.new("RGB",(32,32)).save(out,format="PNG")
        image="data:image/png;base64,"+base64.b64encode(out.getvalue()).decode()
        req={"request_id":str(uuid4()),"purpose":"storyboard","reference_image":None,"result_image":image,"consent":True,"confirmed_reserve":QUALITY_RESERVE}
        spec=quality_spec(req)
        self.assertTrue(spec["storyboard"])
        self.assertEqual(len(spec["messages"][1]["content"]),2)
        self.assertIn("extra or missing limbs",spec["messages"][0]["content"])
        v=quality_answer('{"consistency":"uncertain","lettering":"difference","artifacts":"difference"}',storyboard=True)
        self.assertIn("надписи",v["lettering"]["note"])
        self.assertIn("анатомии",v["artifacts"]["note"])
        req["consent"]=False
        with self.assertRaises(PilotError): quality_spec(req)
