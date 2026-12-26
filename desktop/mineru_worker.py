"""Private, bounded document parser. Deploy separately from the chat gateway."""
import asyncio
import hmac
import json
import os
from pathlib import Path
import shutil
import signal
import tempfile
import zipfile
from aiohttp import web

MAX_BYTES = 8 * 1024 * 1024
MAX_TEXT = 180_000
MAX_RESULT = 2 * 1024 * 1024
MAX_PAGES = 6
FORMATS = {'application/pdf': 'pdf', 'image/jpeg': 'jpg', 'image/png': 'png',
           'image/webp': 'webp', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
           'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx'}


def validate(raw, mime):
    if not raw or len(raw) > MAX_BYTES or mime not in FORMATS:
        raise ValueError('invalid document')
    ext = FORMATS[mime]
    if ext == 'pdf':
        if not raw.startswith(b'%PDF-'): raise ValueError('invalid PDF')
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(raw) as doc:
            if not 1 <= len(doc) <= MAX_PAGES: raise ValueError('page limit')
            for page in doc:
                try:
                    w, h = page.get_size()
                    if not 0 < w <= 2000 or not 0 < h <= 2000: raise ValueError('page dimensions')
                finally: page.close()
    elif ext in ('docx', 'xlsx'):
        from io import BytesIO
        with zipfile.ZipFile(BytesIO(raw)) as z:
            entries = z.infolist()
            if len(entries)>500 or sum(x.file_size for x in entries)>24*1024*1024: raise ValueError('office size')
            if any(x.flag_bits & 1 or x.filename.startswith('/') or '..' in x.filename.split('/') or '\\' in x.filename or x.file_size>8*1024*1024 for x in entries): raise ValueError('unsafe archive')
            if not {'[Content_Types].xml', 'word/document.xml' if ext=='docx' else 'xl/workbook.xml'} <= set(z.namelist()): raise ValueError('invalid office file')
            if any('externalLinks/' in x.filename or 'vbaProject' in x.filename for x in entries): raise ValueError('external links or macros')
            import xml.etree.ElementTree as ET
            for entry in entries:
                if entry.filename.endswith(('.xml','.rels')):
                    xml=z.read(entry)
                    if b'<!DOCTYPE' in xml.upper() or b'<!ENTITY' in xml.upper(): raise ValueError('unsafe XML')
                    if entry.filename.endswith('.rels'):
                        if any(x.attrib.get('TargetMode','').lower()=='external' for x in ET.fromstring(xml)):raise ValueError('external target')
    else:
        from PIL import Image
        from io import BytesIO
        with Image.open(BytesIO(raw)) as im:
            if im.format != {'jpg':'JPEG','png':'PNG','webp':'WEBP'}[ext] or im.width*im.height>12_000_000 or getattr(im,'n_frames',1)!=1: raise ValueError('invalid image')
            im.verify()
    return ext


async def parse(raw, mime):
    if not raw or len(raw)>MAX_BYTES or mime not in FORMATS: raise ValueError('invalid document')
    ext = FORMATS[mime]
    tier = 'flash' if ext in ('docx','xlsx') else 'basic'
    with tempfile.TemporaryDirectory(prefix='velia-parse-') as tmp:
        root = Path(tmp)
        input_path = root / ('input.' + ext)
        input_path.write_bytes(raw)
        output = root / 'result.json'
        env = {**{k:os.environ[k] for k in ('PATH','HOME','LANG','LC_ALL','HF_HOME','LD_LIBRARY_PATH') if k in os.environ}, 'MINERU_TELEMETRY_DISABLED':'1','HF_HUB_OFFLINE':'1',
               'TRANSFORMERS_OFFLINE':'1','MINERU_MODEL_SOURCE':'local','MINERU_MODEL_ONNX_DEVICE':'cpu',
               'MINERU_MAX_CONCURRENT_WINDOWS':'1','OMP_NUM_THREADS':'2',
               'OPENBLAS_NUM_THREADS':'2','MINERU_INTRA_OP_NUM_THREADS':'2'}
        import sys
        proc = await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__).with_name('mineru_parse_once.py')),str(input_path),str(output),tier,mime,
                    env=env,cwd=tmp,stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL,start_new_session=True)
        try:
            async with asyncio.timeout(90): await proc.wait()
        finally:
            if proc.returncode is None:
                try: os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                await proc.wait()
        if proc.returncode == 2: raise ValueError('invalid document')
        if proc.returncode or not output.is_file() or output.stat().st_size>MAX_RESULT: raise RuntimeError('failed parse')
        result = json.loads(output.read_text(encoding='utf-8'))
        text = result['markdown']
        if not text.strip() or len(text)>MAX_TEXT: raise ValueError('empty or too long')
        return {'ok':True,'engine':'MinerU','tier':tier,'markdown':text,'structured':result['structured'],'warning':'verify_against_original'}


def create_app(parser=parse):
    token=os.environ.get('VELIA_MINERU_INTERNAL_TOKEN','')
    if len(token)<32: raise RuntimeError('Missing private worker token')
    slot=asyncio.Lock()
    app=web.Application(client_max_size=MAX_BYTES)
    def reply(data,status=200): return web.json_response(data,status=status,headers={'Cache-Control':'no-store'})
    def authenticated(req): return hmac.compare_digest(req.headers.get('Authorization',''), 'Bearer '+token)
    async def health(req):
        if not authenticated(req): return reply({'ok':False},401)
        return reply({'ok':bool(shutil.which('mineru-kit')),'busy':slot.locked()})
    async def process(req):
        if not authenticated(req): return reply({'ok':False},401)
        if req.content_type not in FORMATS: return reply({'ok':False,'error':'invalid_document'},400)
        if slot.locked(): return reply({'ok':False,'error':'busy'},429)
        async with slot:
            try:
                async with asyncio.timeout(100):
                    raw=await req.read()
                    return reply(await parser(raw,req.content_type))
            except web.HTTPRequestEntityTooLarge: return reply({'ok':False,'error':'document_too_large'},413)
            except (ValueError,zipfile.BadZipFile): return reply({'ok':False,'error':'invalid_document'},400)
            except Exception: return reply({'ok':False,'error':'recognition_unavailable'},503)
    app.router.add_get('/health',health);app.router.add_post('/parse',process)
    return app

if __name__=='__main__':
    web.run_app(create_app(),host='::',port=int(os.environ.get('PORT','8080')),access_log=None)
