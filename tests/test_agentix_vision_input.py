import base64
import io
import sys
import unittest
from types import ModuleType
from unittest.mock import MagicMock,patch
from PIL import Image
from services import agentix_vision_input as vision


def image(fmt='PNG',size=(32,24),animated=False):
    buf=io.BytesIO()
    first=Image.new('RGB',size,'white')
    opts={'save_all':True,'append_images':[Image.new('RGB',size,'black')],'duration':100} if animated else {}
    first.save(buf,format=fmt,**opts)
    return buf.getvalue()


def data(raw,mime='image/png',mode='visual'):
    return {'image':'data:'+mime+';base64,'+base64.b64encode(raw).decode(),'mode':mode}


class InputTests(unittest.TestCase):
    def test_valid_formats(self):
        for fmt,mime in [('PNG','image/png'),('JPEG','image/jpeg'),('WEBP','image/webp')]:
            with self.subTest(fmt=fmt):
                self.assertEqual(vision.verify(vision.normalize(data(image(fmt),mime))),(32,24))

    def test_external_urls_and_unsupported_fields(self):
        for payload in ({'image':'https://example.org/a.png'},{'image':'file:///tmp/a.png'},
                        {'image':'data:image/svg+xml;base64,AAAA'},{**data(image()),'url':'https://example.org'}):
            with self.subTest(payload=str(payload)[:80]),self.assertRaises(vision.VisionError):
                vision.normalize(payload)

    def test_invalid_base64_and_mode(self):
        for payload in ({'image':'data:image/png;base64,!!!!'}, {'image':'data:image/png;base64,A'},data(image(),mode='generate')):
            with self.assertRaises(vision.VisionError): vision.normalize(payload)

    def test_size_limit(self):
        with self.assertRaises(vision.VisionError) as exc:
            vision.normalize(data(b'a'*(vision.MAX_BYTES+1)))
        self.assertEqual(exc.exception.status,413)

    def test_mismatch_and_corruption(self):
        for raw,mime in [(image('JPEG'),'image/png'),(b'not an image','image/png'),(image()[:35],'image/png')]:
            with self.assertRaises(vision.VisionError) as exc:
                vision.verify(vision.normalize(data(raw,mime)))
            self.assertEqual(exc.exception.status,415)

    def test_dimension_limits(self):
        for size in [(4097,1),(3000,3000)]:
            with self.assertRaises(vision.VisionError) as exc:
                vision.verify(vision.normalize(data(image(size=size))))
            self.assertEqual(exc.exception.status,413)

    def test_animation_rejected(self):
        with self.assertRaises(vision.VisionError) as exc:
            vision.verify(vision.normalize(data(image('WEBP',animated=True),'image/webp')))
        self.assertEqual(exc.exception.code,'animated_image_unsupported')

    def test_local_modes_and_no_ocr_fallback(self):
        shared=ModuleType('services.velia_shared_vision'); shared.enabled=MagicMock(return_value=True); shared.describe=MagicMock(return_value='A white rectangle')
        ocr=ModuleType('services.velia_attachment_text_service');ocr.ocr_image=MagicMock(return_value='TEST')
        attachment=ModuleType('services.velia_attachment_service');attachment.AttachmentError=type('AttachmentError',(Exception,),{})
        with patch.dict(sys.modules,{shared.__name__:shared,ocr.__name__:ocr,attachment.__name__:attachment}):
            result=vision.analyze(vision.normalize(data(image(),mode='detail')))
            self.assertTrue(result['visual_analysis']);self.assertTrue(shared.describe.call_args.kwargs['detail'])
            ocr.ocr_image.assert_not_called()
            result=vision.analyze(vision.normalize(data(image(),mode='ocr')))
            self.assertFalse(result['visual_analysis']);self.assertEqual(result['text'],'TEST')
            shared.enabled.return_value=False
            with self.assertRaises(vision.VisionError): vision.analyze(vision.normalize(data(image())))
            self.assertEqual(ocr.ocr_image.call_count,1)

if __name__=='__main__':unittest.main()
