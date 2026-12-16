"""Session-owned Google REST and Shopify Admin tools; credentials never enter plans."""
import asyncio
import base64
from contextlib import contextmanager
from contextvars import ContextVar
from email.message import EmailMessage
from email.utils import getaddresses
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import hashlib
import io
import zipfile
import json
import logging
import math
import os
import re
import secrets
import time
from urllib.parse import quote, urlencode, urlsplit

from aiohttp import ClientSession, ClientTimeout, ClientError
from desktop.figma_connector import FigmaConnector, FigmaError
from desktop.figma_oauth import FigmaOAuth


def tool(name, description, properties, required=()):
    return {'name':name,'description':description,'inputSchema':{'type':'object','properties':properties,'required':list(required),'additionalProperties':False}}

S={'type':'string','maxLength':20000}
TIME={'type':'string','minLength':20,'maxLength':80}
ZONE={'type':'string','maxLength':100}
GOOGLE_OAUTH_SCOPES = ('openid email https://www.googleapis.com/auth/drive.readonly '
    'https://www.googleapis.com/auth/drive.file https://www.googleapis.com/auth/spreadsheets '
    'https://www.googleapis.com/auth/documents https://www.googleapis.com/auth/gmail.readonly '
    'https://www.googleapis.com/auth/gmail.compose https://www.googleapis.com/auth/calendar.events '
    'https://www.googleapis.com/auth/calendar.freebusy '
    'https://www.googleapis.com/auth/tasks https://www.googleapis.com/auth/contacts')
ROWS={'type':'array','maxItems':200,'items':{'type':'array','maxItems':50,'items':{'type':['string','number','boolean','null']}}}
TASK_TEXT={'type':'string','maxLength':1024}
TASK_DATE={'type':'string','description':'Calendar date YYYY-MM-DD','maxLength':10}
RESOURCE={'type':'string','maxLength':200}
CONTACT_NAME={'type':'string','maxLength':200}
CONTACT_FIELDS='names,emailAddresses,phoneNumbers,metadata'
GOOGLE_PERSONAL_TOOLS=[
 tool('tasks_lists','List Google Tasks lists; use returned list_id or @default',{}),
 tool('tasks_list','Read tasks in one list, default @default; includes completed tasks',{'list_id':RESOURCE}),
 tool('tasks_create','Create a Google task; due is a calendar date YYYY-MM-DD, not a time',{'title':TASK_TEXT,'notes':{'type':'string','maxLength':8192},'due':TASK_DATE,'list_id':RESOURCE},['title']),
 tool('tasks_update','Update or complete one task using its exact task_id and list_id from tasks_list',{'task_id':RESOURCE,'list_id':RESOURCE,'title':TASK_TEXT,'notes':{'type':'string','maxLength':8192},'due':TASK_DATE,'status':{'type':'string','enum':['needsAction','completed']}},['task_id']),
 tool('contacts_search','Search Google personal contacts by name, email or phone',{'query':CONTACT_NAME},['query']),
 tool('contacts_create','Create one Google contact',{'name':CONTACT_NAME,'email':{'type':'string','maxLength':320},'phone':CONTACT_NAME},['name']),
 tool('contacts_update','Update one contact using exact resource_name from contacts_search; supplied fields replace existing values',{'resource_name':RESOURCE,'name':CONTACT_NAME,'email':{'type':'string','maxLength':320},'phone':CONTACT_NAME},['resource_name'])
]
GOOGLE_PERSONAL_NAMES={t['name'] for t in GOOGLE_PERSONAL_TOOLS}
GOOGLE_PERSONAL_READ={'tasks_lists','tasks_list','contacts_search'}
GOOGLE_TOOLS=[
 tool('drive_search','Find files by name on Google Drive; exact_document selects exact Google Docs titles',{'query':S,'exact_document':{'type':'boolean'},'exact_name':{'type':'boolean'}},['query']),
 tool('drive_read','Read supported Drive documents, spreadsheets and bounded photo previews',{'file_id':S},['file_id']),
 tool('sheets_create','Create a spreadsheet with rows. Safe formulas are supported.',{'title':S,'rows':ROWS},['title','rows']),
 tool('sheets_read','Read cells from a spreadsheet',{'spreadsheet_id':S,'range':S,'unformatted':{'type':'boolean'}},['spreadsheet_id','range']),
 tool('sheets_write','Write cells in an existing spreadsheet',{'spreadsheet_id':S,'range':S,'rows':ROWS},['spreadsheet_id','range','rows']),
 tool('docs_create','Create a Google document with text',{'title':S,'text':S},['title','text']),
 tool('docs_append','Append literal text to one existing Google document by exact title. Never creates a document.',{'title':{'type':'string','maxLength':200},'text':S},['title','text']),
 tool('gmail_search','Search mail; returns message IDs for gmail_read',{'query':S},['query']),
 tool('gmail_read','Read a message as text',{'message_id':S},['message_id']),
 tool('gmail_draft','Create an email draft. Does not send email.',{'to':S,'subject':S,'body':S},['to','subject','body']),
 tool('gmail_self_draft_find','Find an exact existing draft to the connected account owner for interactive confirmation; no send.',{'subject':{'type':'string','maxLength':300}},['subject']),
 tool('gmail_self_draft_send','Send an existing self-addressed draft only after interactive confirmation of a recent lookup.',{'approval_id':RESOURCE,'confirmed':{'type':'boolean'}},['approval_id','confirmed']),
 tool('calendar_events_list','List primary Google Calendar events; RFC3339 time_min/time_max include UTC offsets.',{'time_min':TIME,'time_max':TIME,'max_results':{'type':'integer','minimum':1,'maximum':50}}),
 tool('calendar_freebusy','Check primary Google Calendar busy intervals without changing the calendar.',{'time_min':TIME,'time_max':TIME,'time_zone':ZONE},['time_min','time_max']),
 tool('calendar_event_create','Create one primary Google Calendar event after explicit user confirmation; no invitations are sent.',{'title':{'type':'string','maxLength':300},'start':TIME,'end':TIME,'time_zone':ZONE,'location':{'type':'string','maxLength':500},'description':{'type':'string','maxLength':2000}},['title','start','end'])]+GOOGLE_PERSONAL_TOOLS
SHOPIFY_TOOLS=[
 tool('shopify_products','List up to 30 products with descriptions and inventory totals',{}),
 tool('shopify_orders','List up to 30 recent orders without customer personal data',{}),
 tool('shopify_product_update','Update a product title or description on explicit request',{'product_id':S,'title':S,'description_html':S},['product_id'])]


def text(data,key,limit=20000):
    value=data.get(key)
    if not isinstance(value,str) or not value.strip() or len(value)>limit or '\x00' in value:
        raise FigmaError('connection_invalid_arguments')
    return value


def identifier(data,key):
    value=text(data,key,200)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',value):
        raise FigmaError('connection_invalid_arguments')
    return value


def safe_cell(value):
    if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')) and not re.fullmatch(r'-?\d+(?:\.\d+)?',value):
        if not value.startswith('='):return "'"+value
        functions=re.findall(r'([A-Za-z_][A-Za-z0-9_.]*)\s*\(',value)
        allowed={'SUM','AVERAGE','COUNT','COUNTA','MIN','MAX','IF','ROUND','ROUNDUP','ROUNDDOWN','ABS','SUMIF','COUNTIF','IFERROR','AND','OR','NOT'}
        if any(name.upper() not in allowed for name in functions) or any(c in value for c in '[]!|\\\r\n') or not re.fullmatch(r'[=A-Za-z0-9_ +*/^%<>,.:;()"$&-]{1,2000}',value):
            return "'"+value
    return value


def rows(data):
    values=data.get('rows')
    if not isinstance(values,list) or not 1<=len(values)<=200:
        raise FigmaError('connection_invalid_arguments')
    for row in values:
        if not isinstance(row,list) or not 1<=len(row)<=50 or any(not isinstance(cell,(str,int,float,bool,type(None))) or isinstance(cell,float) and not math.isfinite(cell) or isinstance(cell,str) and len(cell)>2000 for cell in row):
            raise FigmaError('connection_invalid_arguments')
    return [[safe_cell(cell) for cell in row] for row in values]



def calendar_instant(value):
    if not isinstance(value,str) or not 19<=len(value)<=80:
        raise FigmaError('connection_calendar_time_invalid')
    try:
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        raise FigmaError('connection_calendar_time_invalid') from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise FigmaError('connection_calendar_timezone_required')
    return parsed


def calendar_window(arguments, default=True):
    now=datetime.now(timezone.utc)
    first=arguments.get('time_min') or (now.isoformat() if default else '')
    last=arguments.get('time_max') or ((now+timedelta(days=7)).isoformat() if default else '')
    start,end=calendar_instant(first),calendar_instant(last)
    if not start < end <= start+timedelta(days=31):
        raise FigmaError('connection_calendar_range_invalid')
    return first,last


def calendar_zone(arguments):
    name=arguments.get('time_zone')
    if name is None:return None
    if not isinstance(name,str) or not 1<=len(name)<=100:
        raise FigmaError('connection_calendar_timezone_invalid')
    try:ZoneInfo(name)
    except (ZoneInfoNotFoundError,ValueError):
        raise FigmaError('connection_calendar_timezone_invalid') from None
    return name


def calendar_event_view(event):
    value=lambda key,limit: str(event.get(key) or '')[:limit]
    return {'id':value('id',200),'title':value('summary',300),
            'start':event.get('start',{}),'end':event.get('end',{}),
            'location':value('location',500),'status':value('status',30),
            'url':value('htmlLink',1500)}


def calendar_create_payload(a):
    """Validate a proposed Calendar write before allocating a write receipt.

    This preflight performs no Google API calls, so invalid times/arguments can
    fail definitively without claiming an ambiguous remote write occurred.
    """
    if not isinstance(a, dict):
        raise FigmaError('connection_invalid_arguments')
    allowed={'title','start','end','time_zone','location','description'}
    if set(a)-allowed:
        raise FigmaError('connection_invalid_arguments')
    title=text(a,'title',300)
    start,end=calendar_instant(a.get('start')),calendar_instant(a.get('end'))
    if not start < end <= start+timedelta(hours=24):
        raise FigmaError('connection_calendar_range_invalid')
    zone=calendar_zone(a)
    if zone:
        target_zone=ZoneInfo(zone)
        if (start.utcoffset()!=start.astimezone(target_zone).utcoffset()
                or end.utcoffset()!=end.astimezone(target_zone).utcoffset()):
            raise FigmaError('connection_calendar_timezone_offset_conflict')
    begin={'dateTime':a['start']}
    finish={'dateTime':a['end']}
    if zone:begin['timeZone']=finish['timeZone']=zone
    body={'summary':title,'start':begin,'end':finish}
    if 'location' in a:body['location']=text(a,'location',500)
    if 'description' in a:body['description']=text(a,'description',2000)
    return body


# Task-local tracking: a later rejection cannot erase an earlier accepted write.
_google_accepted_writes = ContextVar('google_accepted_writes', default=None)
_google_log = logging.getLogger('velia.google')


def gmail_draft_payload(a):
    if not isinstance(a, dict) or set(a) != {'to','subject','body'}:
        raise FigmaError('connection_invalid_arguments')
    recipient=text(a,'to',320)
    if not re.fullmatch(r'[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+',recipient):
        raise FigmaError('connection_invalid_arguments')
    subject=text(a,'subject',300)
    if '\r' in subject or '\n' in subject:
        raise FigmaError('connection_invalid_arguments')
    message=EmailMessage()
    try:
        message['To']=recipient
        message['Subject']=subject
        message.set_content(text(a,'body'))
        raw=base64.urlsafe_b64encode(message.as_bytes()).decode()
    except (ValueError, UnicodeError):
        raise FigmaError('connection_invalid_arguments') from None
    return {'message':{'raw':raw}}


def gmail_self_subject(args):
    if not isinstance(args,dict) or set(args)!={'subject'}:
        raise FigmaError('connection_invalid_arguments')
    subject=text(args,'subject',300)
    if any(ch in subject for ch in ('"', '\\', '\r', '\n')):
        raise FigmaError('connection_invalid_arguments')
    return subject


def self_draft_snapshot(draft, own_email, subject):
    """Fail closed unless the draft has exactly one recipient, the current user."""
    if not isinstance(draft,dict) or not isinstance(draft.get('message'),dict):
        return None
    msg=draft['message']
    if not isinstance(msg.get('payload'),dict):
        return None
    headers=msg['payload'].get('headers')
    if not isinstance(headers,list):
        return None
    values={}
    for header in headers:
        if isinstance(header,dict) and isinstance(header.get('name'),str) and isinstance(header.get('value'),str):
            values.setdefault(header['name'].lower(),[]).append(header['value'])
    if values.get('subject') != [subject] or len(values.get('to',[]))!=1:
        return None
    if any(values.get(name) for name in ('cc','bcc','resent-to','resent-cc','resent-bcc')):
        return None
    recipients=getaddresses(values['to'])
    if len(recipients)!=1 or recipients[0][1].lower()!=own_email.lower():
        return None
    try:
        return {'draft_id':identifier(draft,'id'),'message_id':identifier(msg,'id'),'subject':subject,'to':own_email}
    except FigmaError:
        return None


DRIVE_DOC='application/vnd.google-apps.document'
DRIVE_EXPORTS={
    'application/vnd.google-apps.spreadsheet':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.google-apps.presentation':'application/vnd.openxmlformats-officedocument.presentationml.presentation',
}
DRIVE_OFFICE={
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document':'docx',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':'xlsx',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation':'pptx',
}
DRIVE_IMAGES={'image/jpeg':'JPEG','image/png':'PNG','image/webp':'WEBP','image/gif':'GIF'}

def drive_text_receipt(meta, content, partial=False):
    # Keep JSON intact within the connector's 16k text evidence envelope.
    if not isinstance(content,str):raise FigmaError('connection_unavailable',502)
    partial=partial or len(content)>10000
    content=content[:10000]
    result={'file':meta,'text':content,'truncated':partial}
    while len(json.dumps(result,ensure_ascii=False))>13000:
        result['text']=result['text'][:len(result['text'])//2]
        result['truncated']=True
    return result

def drive_binary_receipt(meta, raw, mime):
    if not isinstance(raw,bytes) or not raw or len(raw)>10*1024*1024:
        raise FigmaError('connection_file_too_large',413)
    try:
        if mime in DRIVE_IMAGES:
            from PIL import Image, ImageOps
            with Image.open(io.BytesIO(raw)) as image:
                if image.format!=DRIVE_IMAGES[mime] or image.width*image.height>20000000:
                    raise ValueError('unsupported image')
                width,height=image.size
                image=ImageOps.exif_transpose(image)
                image.thumbnail((360,360))
                image=image.convert('RGB')
                for size in (360,240,160,96):
                    image.thumbnail((size,size))
                    output=io.BytesIO()
                    image.save(output,format='JPEG',quality=55)
                    preview=base64.b64encode(output.getvalue()).decode('ascii')
                    if len(preview)<=10000:
                        return {'file':meta,'image_preview':preview,'width':width,'height':height}
                raise ValueError('preview too large')
        if mime in DRIVE_OFFICE:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                infos=archive.infolist()
                if len(infos)>2000 or sum(i.file_size for i in infos)>40*1024*1024 or any(i.flag_bits&1 for i in infos):
                    raise ValueError('archive bounds')
        parts=[];partial=False
        if mime=='application/pdf':
            from pypdf import PdfReader
            reader=PdfReader(io.BytesIO(raw))
            if reader.is_encrypted:raise ValueError('encrypted PDF')
            partial=len(reader.pages)>40
            for page in reader.pages[:40]:
                parts.append(page.extract_text() or '')
                if sum(map(len,parts))>10000:partial=True;break
        elif DRIVE_OFFICE.get(mime)=='docx':
            from docx import Document
            doc=Document(io.BytesIO(raw))
            parts=[paragraph.text for paragraph in doc.paragraphs]
            for table in doc.tables:
                parts.extend('\t'.join(cell.text for cell in row.cells) for row in table.rows)
        elif DRIVE_OFFICE.get(mime)=='xlsx':
            from openpyxl import load_workbook
            workbook=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
            try:
                partial=len(workbook.worksheets)>8
                for sheet in workbook.worksheets[:8]:
                    parts.append('Лист: '+sheet.title)
                    partial=partial or bool((sheet.max_row or 0)>100 or (sheet.max_column or 0)>30)
                    for row in sheet.iter_rows(max_row=min(sheet.max_row or 100,100),max_col=min(sheet.max_column or 30,30),values_only=True):
                        parts.append('\t'.join('' if v is None else str(v)[:1000] for v in row))
                        if sum(map(len,parts))>10000:partial=True;break
                    if sum(map(len,parts))>10000:break
            finally:workbook.close()
        elif DRIVE_OFFICE.get(mime)=='pptx':
            from pptx import Presentation
            presentation=Presentation(io.BytesIO(raw))
            partial=len(presentation.slides)>40
            for index,slide in enumerate(presentation.slides):
                if index>=40:break
                parts.append('Слайд '+str(index+1))
                for shape in slide.shapes:
                    if shape.has_text_frame:parts.append(shape.text)
                    if shape.has_table:
                        parts.extend('\t'.join(cell.text for cell in row.cells) for row in shape.table.rows)
                if sum(map(len,parts))>10000:partial=True;break
        else:raise ValueError('unsupported type')
        result=drive_text_receipt(meta,'\n'.join(parts).strip(),partial)
        if not result['text']:result['no_extractable_text']=True
        return result
    except FigmaError:raise
    except Exception:
        raise FigmaError('connection_file_preview_unavailable',422) from None


def personal_arguments(name,a):
    schema=next(t['inputSchema'] for t in GOOGLE_PERSONAL_TOOLS if t['name']==name)
    if not isinstance(a,dict) or set(a)-set(schema['properties']) or set(schema['required'])-set(a):
        raise FigmaError('connection_invalid_arguments')
    for key,value in a.items():
        text(a,key,schema['properties'][key]['maxLength'] if 'maxLength' in schema['properties'][key] else 32)
    if 'list_id' in a and a['list_id']!='@default':identifier(a,'list_id')
    if 'task_id' in a:identifier(a,'task_id')
    if 'resource_name' in a and not re.fullmatch(r'people/[A-Za-z0-9_-]{1,180}',a['resource_name']):
        raise FigmaError('connection_invalid_arguments')
    if 'due' in a:
        try:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',a['due']):raise ValueError()
            datetime.strptime(a['due'],'%Y-%m-%d')
        except ValueError:raise FigmaError('connection_invalid_arguments') from None
    if 'status' in a and a['status'] not in {'needsAction','completed'}:
        raise FigmaError('connection_invalid_arguments')
    if 'email' in a and not re.fullmatch(r'[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+',a['email']):
        raise FigmaError('connection_invalid_arguments')
    if name=='tasks_update' and not set(a)&{'title','notes','due','status'}:
        raise FigmaError('connection_invalid_arguments')
    if name=='contacts_update' and not set(a)&{'name','email','phone'}:
        raise FigmaError('connection_invalid_arguments')


def task_view(item):
    if not isinstance(item,dict):raise FigmaError('connection_unavailable',502)
    return {k:item[k] for k in ('id','title','notes','due','status','webViewLink') if k in item}


def contact_view(person):
    if not isinstance(person,dict):raise FigmaError('connection_unavailable',502)
    return {'resource_name':person.get('resourceName'),
            'names':[x.get('displayName') or x.get('givenName','') for x in person.get('names',[])[:10]],
            'emails':[x.get('value') for x in person.get('emailAddresses',[])[:20]],
            'phones':[x.get('value') for x in person.get('phoneNumbers',[])[:20]]}


async def personal_execute(api,c,name,a):
    personal_arguments(name,a)
    if name=='tasks_lists':
        result=await api(c,'GET','/tasks/v1/users/@me/lists',params={'maxResults':100})
        return {'lists':[{'list_id':x.get('id'),'title':x.get('title')} for x in result.get('items',[])[:100]],'more':bool(result.get('nextPageToken'))}
    if name.startswith('tasks_'):
        lid=a.get('list_id','@default')
        path='/tasks/v1/lists/'+quote(lid,safe='@')+'/tasks'
        if name=='tasks_list':
            result=await api(c,'GET',path,params={'maxResults':100,'showCompleted':'true','showHidden':'true'})
            return {'list_id':lid,'tasks':[task_view(x) for x in result.get('items',[])[:100]],'more':bool(result.get('nextPageToken'))}
        body={k:a[k] for k in ('title','notes','status') if k in a}
        if 'due' in a:body['due']=a['due']+'T00:00:00.000Z'
        if name=='tasks_create':
            result=await api(c,'POST',path,data=body)
            tid=identifier({'id':result.get('id')},'id')
        else:
            tid=a['task_id']
            result=await api(c,'PATCH',path+'/'+quote(tid,safe=''),data=body)
            if result.get('id')!=tid:raise FigmaError('connection_unavailable',502)
        verified=await api(c,'GET',path+'/'+quote(tid,safe=''))
        if verified.get('id')!=tid or any(verified.get(k)!=v for k,v in body.items() if k!='due') or ('due' in body and str(verified.get('due',''))[:10]!=a['due']):
            raise FigmaError('connection_unavailable',502)
        return {'task':task_view(verified),'verified':True,'created':name=='tasks_create'}
    if name=='contacts_search':
        # People API requires a warm-up request to refresh its search cache.
        await api(c,'GET','/v1/people:searchContacts',params={'query':'','readMask':CONTACT_FIELDS,'pageSize':30})
        result=await api(c,'GET','/v1/people:searchContacts',params={'query':a['query'],'readMask':CONTACT_FIELDS,'pageSize':30})
        return {'contacts':[contact_view(x['person']) for x in result.get('results',[])[:30] if isinstance(x,dict) and isinstance(x.get('person'),dict)]}
    body={}
    if 'name' in a:body['names']=[{'unstructuredName':a['name']}]
    if 'email' in a:body['emailAddresses']=[{'value':a['email']}]
    if 'phone' in a:body['phoneNumbers']=[{'value':a['phone']}]
    if name=='contacts_create':
        result=await api(c,'POST','/v1/people:createContact',params={'personFields':CONTACT_FIELDS},data=body)
        resource=result.get('resourceName')
    else:
        resource=a['resource_name']
        previous=await api(c,'GET','/v1/'+resource,params={'personFields':CONTACT_FIELDS})
        sources=[x for x in previous.get('metadata',{}).get('sources',[]) if x.get('type')=='CONTACT' and x.get('etag')]
        if previous.get('resourceName')!=resource or not sources:
            raise FigmaError('connection_invalid_arguments',400,definitive_rejection=True)
        fields=','.join(body)
        payload={**body,'resourceName':resource,'metadata':{'sources':sources}}
        result=await api(c,'PATCH','/v1/'+resource+':updateContact',params={'updatePersonFields':fields,'personFields':CONTACT_FIELDS},data=payload)
        if result.get('resourceName')!=resource:raise FigmaError('connection_unavailable',502)
    if not isinstance(resource,str) or not re.fullmatch(r'people/[A-Za-z0-9_-]{1,180}',resource):
        raise FigmaError('connection_unavailable',502)
    verified=await api(c,'GET','/v1/'+resource,params={'personFields':CONTACT_FIELDS})
    if verified.get('resourceName')!=resource:raise FigmaError('connection_unavailable',502)
    view=contact_view(verified)
    if ('name' in a and a['name'] not in view['names']) or ('email' in a and a['email'] not in view['emails']) or ('phone' in a and a['phone'] not in view['phones']):
        raise FigmaError('connection_unavailable',502)
    return {'contact':view,'verified':True,'created':name=='contacts_create'}


class WorkspaceConnector(FigmaConnector):
    def __init__(self, provider, request=None, *, persistent_store=None):
        super().__init__(pair_required=False)
        self.provider=provider
        self.api_request=request or self.api
        self.tools={item['name']:item for item in (GOOGLE_TOOLS if provider=='google' else SHOPIFY_TOOLS)}
        self.read_only_tools=({'drive_search','drive_read','sheets_read','gmail_search','gmail_read','gmail_self_draft_find',
                               'calendar_events_list','calendar_freebusy'} | GOOGLE_PERSONAL_READ if provider=='google' else
                              {'shopify_products','shopify_orders'})
        self.persistent_store=persistent_store if provider=='google' else None
        self.restore_lock=asyncio.Lock()

    async def call(self, owner, data):
        if self.provider=='google' and isinstance(data,dict):
            name=data.get('name')
            args=data.get('arguments')
            if name in GOOGLE_PERSONAL_NAMES:
                personal_arguments(name,args)
            elif name=='calendar_event_create':
                calendar_create_payload(args)
            elif name=='gmail_draft':
                gmail_draft_payload(args)
            elif name=='gmail_self_draft_find':
                gmail_self_subject(args)
            elif name=='gmail_self_draft_send':
                if not isinstance(args,dict) or set(args)!={'approval_id','confirmed'} or args.get('confirmed') is not True:
                    raise FigmaError('connection_invalid_arguments')
                identifier(args,'approval_id')
            elif name in ('docs_create','docs_append','sheets_create','sheets_write'):
                if not isinstance(args,dict):
                    raise FigmaError('connection_invalid_arguments')
                if name in ('docs_create','docs_append'):
                    if set(args)!={'title','text'}:raise FigmaError('connection_invalid_arguments')
                    text(args,'title',200);text(args,'text')
                elif name=='sheets_create':
                    if set(args)!={'title','rows'}:raise FigmaError('connection_invalid_arguments')
                    text(args,'title',200);rows(args)
                else:
                    if set(args)!={'spreadsheet_id','range','rows'}:raise FigmaError('connection_invalid_arguments')
                    identifier(args,'spreadsheet_id');text(args,'range',200);rows(args)
        return await super().call(owner,data)

    async def connect(self,owner,token,*,oauth_expires=None,refresh_token=None,persist=True):
        result=await super().connect(owner,token,oauth_expires=oauth_expires)
        if persist and self.persistent_store is not None:
            if not oauth_expires:
                self.connections.pop(owner,None)
                raise FigmaError('connection_storage_unavailable',503)
            try:
                await asyncio.to_thread(self.persistent_store.save,owner[0],
                    access_token=token,refresh_token=refresh_token,expires_at=oauth_expires,
                    client_id=self.oauth.google_config()['client_id'])
            except Exception:
                self.connections.pop(owner,None)
                raise FigmaError('connection_storage_unavailable',503) from None
        return result

    async def restore(self,owner):
        """Restore Google access after Railway cold starts or a new browser session."""
        if self.persistent_store is None or self.provider!='google':
            return
        if owner in self.connections:
            self.prune()
            if owner in self.connections:
                return
        async with self.restore_lock:
            self.prune()
            if owner in self.connections:
                return
            client_id=self.oauth.google_config()['client_id']
            if not client_id:
                return
            try:
                saved=await asyncio.to_thread(self.persistent_store.load,owner[0],client_id=client_id)
            except Exception:
                raise FigmaError('connection_storage_unavailable',503) from None
            if not saved:
                return
            expires=float(saved['expires_at'])
            access=saved['access_token']
            refresh=saved.get('refresh_token')
            if expires<=time.time()+90:
                if not refresh:
                    await self.forget(owner)
                    return
                try:
                    renewed=await self.oauth.google_refresh(refresh)
                except FigmaError as error:
                    if error.code=='connection_authorization_revoked':
                        await self.forget(owner)
                        return
                    raise
                access=renewed['access_token']
                expires=time.time()+min(renewed['expires_in'],3600)
                await self.connect(owner,access,oauth_expires=expires,
                                   refresh_token=renewed.get('refresh_token') or refresh)
            else:
                await self.connect(owner,access,oauth_expires=expires,persist=False)

    async def forget(self,owner):
        self.disconnect(owner)
        if self.persistent_store is not None:
            try:
                await asyncio.to_thread(self.persistent_store.delete,owner[0])
            except Exception:
                raise FigmaError('connection_storage_unavailable',503) from None

    async def api(self, connection, method, path, *, data=None, params=None, plain=False, binary=False):
        if self.provider=='google':
            if path.startswith('/gmail/'):
                origin='https://gmail.googleapis.com'
            elif path.startswith('/v4/spreadsheets'):
                origin='https://sheets.googleapis.com'
            elif path.startswith('/v1/documents'):
                origin='https://docs.googleapis.com'
            elif path.startswith('/tasks/v1/'):
                origin='https://tasks.googleapis.com'
            elif path.startswith('/v1/people'):
                origin='https://people.googleapis.com'
            elif path=='/v1/userinfo':
                origin='https://openidconnect.googleapis.com'
            else:
                origin='https://www.googleapis.com'
            headers={'Authorization':'Bearer '+connection['token']}
        else:
            shop=connection.get('shop','')
            if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,61}\.myshopify\.com',shop):
                raise FigmaError('connection_connect_required',409)
            origin='https://'+shop
            headers={'X-Shopify-Access-Token':connection['token']}
        try:
            async with ClientSession(timeout=ClientTimeout(total=30),trust_env=False) as client:
                async with client.request(method,origin+path,params=params,json=data,headers=headers,allow_redirects=False) as response:
                    if response.status not in {200,201}:
                        service=next((label for prefix,label in (
                            ('/calendar/v3/','calendar'),('/gmail/','gmail'),
                            ('/v4/spreadsheets','sheets'),('/v1/documents','docs'),
                            ('/drive/','drive'),('/tasks/v1/','tasks'),('/v1/people','contacts')) if path.startswith(prefix)),None)
                        if self.provider=='google' and service and response.status in {400,401,403,404,429}:
                            # Only explicit upstream rejection statuses are definitive.
                            # Never expose the upstream error message or user data.
                            candidates=[]
                            raw=await response.content.read(8193)
                            if len(raw)<=8192:
                                try:
                                    fault=json.loads(raw)
                                    error=fault.get('error',{}) if isinstance(fault,dict) else {}
                                    if isinstance(error,dict):
                                        for key in ('details','errors'):
                                            items=error.get(key)
                                            if isinstance(items,list):
                                                candidates.extend(item.get('reason') for item in items if isinstance(item,dict))
                                except (ValueError,TypeError,UnicodeError):
                                    pass
                            prefix='connection_'+service+'_'
                            if response.status==403 and ('SERVICE_DISABLED' in candidates or 'accessNotConfigured' in candidates):
                                code,status=prefix+'api_disabled',503
                            elif response.status==403 and ('ACCESS_TOKEN_SCOPE_INSUFFICIENT' in candidates or 'insufficientPermissions' in candidates):
                                code,status=prefix+'permissions_required',403
                            elif response.status==429 or (response.status==403 and any(x in candidates for x in ('rateLimitExceeded','userRateLimitExceeded','quotaExceeded'))):
                                code,status=prefix+'rate_limited',429
                            elif response.status==400:
                                code,status=prefix+'request_invalid',400
                            elif response.status==404:
                                code,status=prefix+'not_found',404
                            else:
                                code,status='connection_access_denied',403
                            raise FigmaError(code,status,definitive_rejection=_google_accepted_writes.get()==0)
                        if response.status in {401,403}:
                            raise FigmaError('connection_access_denied',403)
                        raise FigmaError('connection_unavailable',503)
                    accepted=_google_accepted_writes.get()
                    if self.provider=='google' and method in {'POST','PUT','PATCH','DELETE'} and accepted is not None:
                        _google_accepted_writes.set(accepted+1)
                    if binary:
                        body=bytearray()
                        async for chunk in response.content.iter_chunked(65536):
                            body.extend(chunk)
                            if len(body)>10*1024*1024:raise FigmaError('connection_file_too_large',413)
                        return bytes(body)
                    # StreamReader.read(n) may return before the whole response has
                    # arrived. A truncated create receipt must never prevent the
                    # next step of a document write or trigger a duplicate create.
                    body=bytearray()
                    async for chunk in response.content.iter_chunked(65536):
                        body.extend(chunk)
                        if len(body)>1000000:
                            raise FigmaError('connection_response_too_large',502)
                    if plain:
                        return body.decode()[:24000]
                    try:
                        return json.loads(body)
                    except (ValueError,UnicodeError):
                        if self.provider=='google':
                            _google_log.warning('VELIA_GOOGLE_RESPONSE_INVALID_JSON status=%d bytes=%d method=%s',
                                response.status,len(body),method)
                        raise FigmaError('connection_unavailable',503) from None
        except (ClientError,TimeoutError,ValueError,UnicodeError):
            raise FigmaError('connection_unavailable',503) from None

    async def rpc(self, connection, method, params=None, *, notification=False):
        if method=='initialize':return {'protocolVersion':'2025-03-26'}
        if method=='notifications/initialized':return {}
        if method=='tools/list':return {'tools':list(self.tools.values())}
        if method=='ping':
            if self.provider=='google':await self.api_request(connection,'GET','/v1/userinfo')
            else:await self.graphql(connection,'{shop{name}}')
            return {}
        name=params['name']; data=params['arguments']
        schema=self.tools.get(name,{}).get('inputSchema',{})
        if not schema or set(data)-set(schema['properties']) or set(schema['required'])-set(data):
            raise FigmaError('connection_invalid_arguments')
        if self.provider=='google':
            marker=_google_accepted_writes.set(0)
            try:
                result=await self.execute(connection,name,data)
                _google_log.info('VELIA_GOOGLE_TOOL_OK tool=%s accepted_writes=%d',name,_google_accepted_writes.get())
            except FigmaError as exc:
                # Only fixed tool names, error codes and counts; never log account data.
                _google_log.warning('VELIA_GOOGLE_TOOL_FAILED tool=%s code=%s status=%d accepted_writes=%d',
                    name,exc.code,exc.status,_google_accepted_writes.get())
                raise
            finally:
                _google_accepted_writes.reset(marker)
        else:
            result=await self.execute(connection,name,data)
        return {'content':[{'type':'text','text':json.dumps(result,ensure_ascii=False)}]}

    async def graphql(self,c,query,variables=None):
        result=await self.api_request(c,'POST','/admin/api/2026-10/graphql.json',data={'query':query,'variables':variables or {}})
        if result.get('errors'):
            raise FigmaError('connection_operation_failed',400)
        return result.get('data',{})

    async def secretary_read(self, owner, action, args):
        from desktop.secretary_mail import read
        if self.provider != 'google':
            raise FigmaError('connection_unknown_tool')
        return await read(self, owner, action, args)

    async def secretary_draft(self, owner, args):
        from desktop.secretary_mail import save_draft
        if self.provider != 'google':
            raise FigmaError('connection_unknown_tool')
        return await save_draft(self, owner, args)

    @staticmethod
    def docs_plain_text(stored,did):
        if not isinstance(stored,dict) or stored.get('documentId')!=did:
            raise FigmaError('connection_unavailable',502)
        body=stored.get('body')
        paragraphs=body.get('content') if isinstance(body,dict) else None
        if not isinstance(paragraphs,list):
            raise FigmaError('connection_unavailable',502)
        fragments=[]
        for part in paragraphs:
            if not isinstance(part,dict):raise FigmaError('connection_unavailable',502)
            paragraph=part.get('paragraph')
            if paragraph is None and 'sectionBreak' in part:continue
            if not isinstance(paragraph,dict):raise FigmaError('connection_unavailable',502)
            for element in paragraph.get('elements',[]):
                run=element.get('textRun') if isinstance(element,dict) else None
                value=run.get('content') if isinstance(run,dict) else None
                if not isinstance(value,str):raise FigmaError('connection_unavailable',502)
                fragments.append(value)
        return ''.join(fragments)

    async def execute(self,c,name,a):
        api=self.api_request
        if name in GOOGLE_PERSONAL_NAMES:
            return await personal_execute(api,c,name,a)
        if name=='drive_search':
            query=text(a,'query',500).replace('\\','\\\\').replace("'","\\'")
            exact=a.get('exact_document',False)
            exact_name=a.get('exact_name',False)
            if not isinstance(exact,bool) or not isinstance(exact_name,bool) or exact and exact_name:raise FigmaError('connection_invalid_arguments')
            condition=("mimeType = 'application/vnd.google-apps.document' and name = '" if exact else "name contains '")+query+"'"
            params={'q':'trashed = false and '+condition,'pageSize':30,'fields':'files(id,name,mimeType,webViewLink),nextPageToken'}
            if exact_name:
                params['q']="trashed = false and (name = '"+query+"' or name contains '"+query+".')"
            if exact or exact_name:
                params['fields']='files(id,name,mimeType,webViewLink,modifiedTime),nextPageToken,incompleteSearch'
                params['orderBy']='modifiedTime desc'
            return await api(c,'GET','/drive/v3/files',params=params)
        if name=='drive_read':
            file=identifier(a,'file_id');path='/drive/v3/files/'+file
            meta=await api(c,'GET',path,params={'fields':'id,name,mimeType'})
            mime=meta.get('mimeType','')
            if meta.get('id')!=file or not isinstance(meta.get('name'),str) or len(meta['name'])>1000:
                raise FigmaError('connection_unavailable',502)
            meta={key:meta[key] for key in ('id','name','mimeType') if key in meta}
            if mime==DRIVE_DOC:
                content=await api(c,'GET',path+'/export',params={'mimeType':'text/plain'},plain=True)
                return drive_text_receipt(meta,content)
            if mime.startswith('text/') or mime in {'application/json','application/xml'}:
                content=await api(c,'GET',path,params={'alt':'media'},plain=True)
                return drive_text_receipt(meta,content)
            if mime in DRIVE_EXPORTS:
                export=DRIVE_EXPORTS[mime]
                raw=await api(c,'GET',path+'/export',params={'mimeType':export},binary=True)
                return await asyncio.to_thread(drive_binary_receipt,meta,raw,export)
            if mime in DRIVE_OFFICE or mime in DRIVE_IMAGES or mime=='application/pdf':
                raw=await api(c,'GET',path,params={'alt':'media'},binary=True)
                return await asyncio.to_thread(drive_binary_receipt,meta,raw,mime)
            return {'file':meta,'unsupported_preview':True}
        if name=='sheets_create':
            values=rows(a)
            result=await api(c,'POST','/v4/spreadsheets',data={'properties':{'title':text(a,'title',200)},'sheets':[{'properties':{'title':'Лист 1'}}]})
            sid=identifier({'id':result['spreadsheetId']},'id')
            await api(c,'PUT','/v4/spreadsheets/'+sid+'/values/A1',params={'valueInputOption':'USER_ENTERED'},data={'values':values})
            return {'spreadsheet_id':sid,'url':result.get('spreadsheetUrl')}
        if name in {'sheets_read','sheets_write'}:
            sid=identifier(a,'spreadsheet_id');target=text(a,'range',200)
            path='/v4/spreadsheets/'+sid+'/values/'+quote(target,safe='')
            if name=='sheets_read':
                if 'unformatted' in a and type(a['unformatted']) is not bool:
                    raise FigmaError('connection_invalid_arguments')
                if a.get('unformatted'):return await api(c,'GET',path,params={'valueRenderOption':'UNFORMATTED_VALUE'})
                return await api(c,'GET',path)
            return await api(c,'PUT',path,params={'valueInputOption':'USER_ENTERED'},data={'values':rows(a)})
        if name=='docs_create':
            content=text(a,'text')
            _google_log.info('VELIA_GOOGLE_DOCS_CREATE_STARTED')
            result=await api(c,'POST','/v1/documents',data={'title':text(a,'title',200)},params={'fields':'documentId'})
            did=result.get('documentId') if isinstance(result,dict) else None
            if not isinstance(did,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',did):
                _google_log.warning('VELIA_GOOGLE_DOCS_CREATE_RECEIPT_INVALID')
                raise FigmaError('connection_unavailable',502)
            _google_log.info('VELIA_GOOGLE_DOCS_FILE_CREATED')
            try:
                await api(c,'POST','/v1/documents/'+did+':batchUpdate',data={'requests':[{'insertText':{'location':{'index':1},'text':content}}]})
            except FigmaError as exc:
                _google_log.warning('VELIA_GOOGLE_DOCS_CONTENT_UNCONFIRMED code=%s status=%d',exc.code,exc.status)
                # The file already exists. Preserve the uncertain write receipt; do not recreate.
                raise
            _google_log.info('VELIA_GOOGLE_DOCS_CONTENT_WRITTEN')
            # Confirm the actual stored text, not just the HTTP write status.
            # Never issue a second create or insert after an uncertain write.
            # A full GET avoids invalid partial-field masks and preserves the
            # same bounded response limit used by all Google API requests.
            stored=await api(c,'GET','/v1/documents/'+did)
            actual=self.docs_plain_text(stored,did)
            expected=content.replace('\r\n','\n').replace('\r','\n')
            if actual!=expected+'\n' and not (expected.endswith('\n') and actual==expected):
                _google_log.warning('VELIA_GOOGLE_DOCS_CONTENT_VERIFICATION_FAILED')
                raise FigmaError('connection_unavailable',502)
            _google_log.info('VELIA_GOOGLE_DOCS_CONTENT_VERIFIED')
            return {'document_id':did,'url':'https://docs.google.com/document/d/'+did+'/edit'}
        if name=='docs_append':
            title=text(a,'title',200)
            addition=text(a,'text').replace('\r\n','\n').replace('\r','\n')
            found=await self.execute(c,'drive_search',{'query':title,'exact_document':True})
            files=found.get('files') if isinstance(found,dict) else None
            if not isinstance(files,list) or found.get('nextPageToken') or found.get('incompleteSearch'):
                return {'appended':False,'reason':'ambiguous'}
            matches=[f for f in files if isinstance(f,dict) and f.get('name')==title and f.get('mimeType')==DRIVE_DOC]
            if len(matches)!=1:
                return {'appended':False,'reason':'ambiguous' if matches else 'not_found'}
            did=identifier(matches[0],'id')
            path='/v1/documents/'+did
            stored=await api(c,'GET',path)
            # Refuse complex/multi-tab content rather than modify an uncertain target.
            try:
                before=self.docs_plain_text(stored,did)
            except FigmaError:
                return {'appended':False,'reason':'unsupported'}
            revision=stored.get('revisionId')
            if not isinstance(revision,str) or not revision or len(revision)>500 or not before.endswith('\n'):
                return {'appended':False,'reason':'unsupported'}
            existing=before[:-1]
            if existing==addition or existing.endswith('\n'+addition):
                return {'appended':False,'already_present':True,'document_id':did}
            inserted=('\n' if existing else '')+addition
            # The required revision prevents writing over a concurrent edit.
            # End-of-segment avoids UTF-16 index arithmetic for emoji/non-Latin text.
            await api(c,'POST',path+':batchUpdate',data={
                'writeControl':{'requiredRevisionId':revision},
                'requests':[{'insertText':{'endOfSegmentLocation':{},'text':inserted}}]})
            after=await api(c,'GET',path)
            if self.docs_plain_text(after,did)!=existing+inserted+'\n':
                _google_log.warning('VELIA_GOOGLE_DOCS_APPEND_VERIFICATION_FAILED')
                raise FigmaError('connection_unavailable',502)
            _google_log.info('VELIA_GOOGLE_DOCS_APPEND_VERIFIED')
            return {'appended':True,'document_id':did}
        if name=='gmail_search':return await api(c,'GET','/gmail/v1/users/me/messages',params={'q':text(a,'query',500),'maxResults':30})
        if name=='gmail_read':
            result=await api(c,'GET','/gmail/v1/users/me/messages/'+identifier(a,'message_id'),params={'format':'full'})
            def body(part):
                value=''
                if part.get('mimeType')=='text/plain':
                    raw=part.get('body',{}).get('data','');value=base64.urlsafe_b64decode(raw+'='*(-len(raw)%4)).decode(errors='replace')[:20000]
                return value+''.join(body(child) for child in part.get('parts',[])[:20])
            payload=result.get('payload',{})
            headers={item['name']:item['value'] for item in payload.get('headers',[]) if item.get('name','').lower() in {'from','to','subject','date'}}
            return {'id':result['id'],'headers':headers,'text':body(payload)[:20000] or result.get('snippet','')}
        if name=='gmail_self_draft_find':
            subject=gmail_self_subject(a)
            c.pop('gmail_self_approval',None)
            profile=await api(c,'GET','/v1/userinfo')
            own=profile.get('email') if isinstance(profile,dict) else None
            if not isinstance(own,str) or not re.fullmatch(r'[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+',own):
                raise FigmaError('connection_access_denied',403)
            result=await api(c,'GET','/gmail/v1/users/me/drafts',params={'q':'subject:"'+subject+'"','maxResults':20})
            items=result.get('drafts',[]) if isinstance(result,dict) else None
            if not isinstance(items,list) or len(items)>20 or result.get('nextPageToken'):
                return {'found':False,'reason':'ambiguous'}
            matches=[]
            for item in items:
                if not isinstance(item,dict):continue
                did=identifier(item,'id')
                draft=await api(c,'GET','/gmail/v1/users/me/drafts/'+did,params={'format':'full'})
                match=self_draft_snapshot(draft,own,subject)
                if match and match['draft_id']==did:matches.append(match)
                if len(matches)>1:return {'found':False,'reason':'ambiguous'}
            if len(matches)!=1:return {'found':False,'reason':'not_found'}
            snapshot=matches[0]
            approval_id=secrets.token_hex(16)
            c['gmail_self_approval']={'id':approval_id,'expires':time.monotonic()+120,'snapshot':snapshot}
            return {'found':True,'approval_id':approval_id,'subject':subject,'to':own}
        if name=='gmail_self_draft_send':
            approval=c.pop('gmail_self_approval',None)
            if (a.get('confirmed') is not True or not approval or approval['id']!=a.get('approval_id')
                    or approval['expires']<time.monotonic()):
                raise FigmaError('connection_invalid_arguments',400,definitive_rejection=True)
            snapshot=approval['snapshot']
            profile=await api(c,'GET','/v1/userinfo')
            if not isinstance(profile,dict) or profile.get('email')!=snapshot['to']:
                raise FigmaError('connection_access_denied',403,definitive_rejection=True)
            draft=await api(c,'GET','/gmail/v1/users/me/drafts/'+snapshot['draft_id'],params={'format':'full'})
            if self_draft_snapshot(draft,snapshot['to'],snapshot['subject'])!=snapshot:
                raise FigmaError('connection_invalid_arguments',409,definitive_rejection=True)
            result=await api(c,'POST','/gmail/v1/users/me/drafts/send',data={'id':snapshot['draft_id']})
            if not isinstance(result,dict):raise FigmaError('connection_unavailable',502)
            mid=identifier(result,'id')
            if 'SENT' not in result.get('labelIds',[]):
                message=await api(c,'GET','/gmail/v1/users/me/messages/'+mid,params={'format':'minimal'})
                if not isinstance(message,dict) or message.get('id')!=mid or 'SENT' not in message.get('labelIds',[]):
                    raise FigmaError('connection_unavailable',502)
            return {'sent':True,'message_id':mid,'subject':snapshot['subject'],'to':snapshot['to']}
        if name=='gmail_draft':
            result=await api(c,'POST','/gmail/v1/users/me/drafts',data=gmail_draft_payload(a))
            draft_id=result.get('id') if isinstance(result,dict) else None
            if not isinstance(draft_id,str) or not draft_id.strip():
                raise FigmaError('connection_unavailable',502)
            return {'draft_id':draft_id,'sent':False}
        if name=='calendar_events_list':
            first,last=calendar_window(a)
            amount=a.get('max_results',30)
            if isinstance(amount,bool) or not isinstance(amount,int) or not 1<=amount<=50:
                raise FigmaError('connection_invalid_arguments')
            result=await api(c,'GET','/calendar/v3/calendars/primary/events',params={
                'timeMin':first,'timeMax':last,'maxResults':amount,
                'singleEvents':'true','orderBy':'startTime',
                'fields':'items(id,summary,start,end,location,status,htmlLink),timeZone,nextPageToken'})
            values=result.get('items',[])
            if not isinstance(values,list):raise FigmaError('connection_unavailable',503)
            return {'events':[calendar_event_view(event) for event in values[:50] if isinstance(event,dict)],
                    'time_zone':str(result.get('timeZone') or '')[:100],
                    'more':bool(result.get('nextPageToken'))}
        if name=='calendar_freebusy':
            first,last=calendar_window(a,default=False)
            zone=calendar_zone(a)
            body={'timeMin':first,'timeMax':last,'items':[{'id':'primary'}]}
            if zone:body['timeZone']=zone
            result=await api(c,'POST','/calendar/v3/freeBusy',data=body)
            calendars=result.get('calendars',{})
            if not isinstance(calendars,dict) or len(calendars)!=1:
                raise FigmaError('connection_calendar_availability_unavailable',502)
            primary=next(iter(calendars.values()))
            if not isinstance(primary,dict) or primary.get('errors'):
                raise FigmaError('connection_calendar_availability_unavailable',502)
            windows=primary.get('busy')
            error='connection_calendar_availability_unavailable'
            if not isinstance(windows,list):raise FigmaError(error,502)
            for window in windows[:100]:
                if not isinstance(window,dict):raise FigmaError(error,502)
                try:
                    if calendar_instant(window.get('start'))>=calendar_instant(window.get('end')):
                        raise ValueError()
                except (ValueError,FigmaError):
                    raise FigmaError(error,502) from None
            return {'busy':[{'start':w['start'],'end':w['end']} for w in windows[:100]],
                    'time_min':first,'time_max':last,'time_zone':zone or str(result.get('timeZone') or '')[:100],
                    'truncated':len(windows)>100}
        if name=='calendar_event_create':
            body=calendar_create_payload(a)
            result=await api(c,'POST','/calendar/v3/calendars/primary/events',
                params={'sendUpdates':'none'},data=body)
            event_id=result.get('id') if isinstance(result,dict) else None
            if not isinstance(event_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,1024}',event_id):
                raise FigmaError('connection_calendar_creation_unconfirmed',502)
            # Verify the very same event in the very same primary calendar. No second write.
            # Mission receipts depend on this readback; sendUpdates=none belongs only to POST.
            verified=await api(c,'GET','/calendar/v3/calendars/primary/events/'+quote(event_id,safe=''))
            if not isinstance(verified,dict) or verified.get('id')!=event_id or verified.get('status')=='cancelled':
                raise FigmaError('connection_calendar_creation_unconfirmed',502)
            event=calendar_event_view(verified)
            organizer=verified.get('organizer')
            if isinstance(organizer,dict) and organizer.get('self') is True:
                email=organizer.get('email')
                if isinstance(email,str) and re.fullmatch(r'[^\s<>@]+@[^\s<>@]+',email) and len(email)<=320:
                    event['calendar_account']=email
            _google_log.info('VELIA_GOOGLE_CALENDAR_EVENT_VERIFIED')
            return {'event':event,'created':True,'verified':True,'invitations_sent':False}
        if name=='shopify_products':return await self.graphql(c,'{products(first:30){nodes{id title description totalInventory status}}}')
        if name=='shopify_orders':return await self.graphql(c,'{orders(first:30,sortKey:CREATED_AT,reverse:true){nodes{id name createdAt displayFinancialStatus displayFulfillmentStatus currentTotalPriceSet{shopMoney{amount currencyCode}}}}}')
        if name=='shopify_product_update':
            pid=text(a,'product_id',100)
            if not re.fullmatch(r'gid://shopify/Product/[0-9]+',pid) or not ({'title','description_html'} & set(a)):
                raise FigmaError('connection_invalid_arguments')
            update={'id':pid}
            if 'title' in a:update['title']=text(a,'title',200)
            if 'description_html' in a:update['descriptionHtml']=text(a,'description_html')
            result=await self.graphql(c,'mutation($product:ProductUpdateInput!){productUpdate(product:$product){product{id title} userErrors{field message}}}',{'product':update})
            if result.get('productUpdate',{}).get('userErrors'):raise FigmaError('connection_operation_failed')
            return result
        raise FigmaError('connection_unknown_tool')


class WorkspaceOAuth(FigmaOAuth):
    def __init__(self,bridge,origin,provider,upstream):
        super().__init__(bridge,origin)
        self.provider=provider;self.upstream=upstream
        self.settings={"issuer":"https://accounts.google.com" if provider=="google" else "https://accounts.shopify.com"}
        self.return_callback=(origin.rstrip('/')+'/web-api/v1/velia/oauth/google/callback' if provider=='google'
                              else origin.rstrip('/')+'/web-api/v1/connections/'+provider+'/callback')
        self.access=ContextVar('workspace_access',default=None)
    @contextmanager
    def authentication(self,access):
        token=self.access.set(access)
        try:yield
        finally:self.access.reset(token)
    def google_config(self):
        """Google client credentials live exclusively in the Velia gateway, not DeepAlpha."""
        client_id=os.getenv('VELIA_GOOGLE_OAUTH_CLIENT_ID','').strip()
        secret=os.getenv('VELIA_GOOGLE_OAUTH_CLIENT_SECRET','')
        target=urlsplit(self.return_callback)
        valid=bool(client_id and secret and target.scheme=='https' and target.hostname
                   and not target.username and not target.password and not target.fragment
                   and target.path=='/web-api/v1/velia/oauth/google/callback')
        return {'ok':True,'configured':valid,'client_id':client_id if valid else '',
                'redirect_uri':self.return_callback if valid else '', 'scope':GOOGLE_OAUTH_SCOPES}

    async def _google_token(self,body,*,refresh=False):
        """Exchange/renew tokens only over Google's fixed HTTPS endpoint."""
        try:
            async with ClientSession(timeout=ClientTimeout(total=20),trust_env=False) as client:
                async with client.post('https://oauth2.googleapis.com/token',data=body,allow_redirects=False) as response:
                    if response.status!=200:
                        if refresh and response.status in (400,401):
                            # Only invalid_grant proves the user's refresh credential was revoked.
                            detail=await response.content.read(4097)
                            if len(detail)<=4096:
                                try:
                                    failure=json.loads(detail)
                                    if isinstance(failure,dict) and failure.get('error')=='invalid_grant':
                                        raise FigmaError('connection_authorization_revoked',409)
                                except (ValueError,UnicodeError):
                                    pass
                        raise FigmaError('connection_authorization_failed' if response.status<500 else 'connection_authorization_unavailable',
                                         400 if response.status<500 else 503)
                    payload=await response.content.read(64001)
        except (ClientError, OSError, asyncio.TimeoutError):
            raise FigmaError('connection_authorization_unavailable',503) from None
        if len(payload)>64000:raise FigmaError('connection_authorization_failed',400)
        try:result=json.loads(payload)
        except (UnicodeError, ValueError):raise FigmaError('connection_authorization_failed',400) from None
        if not isinstance(result,dict):raise FigmaError('connection_authorization_failed',400)
        token=result.get('access_token')
        lifetime=result.get('expires_in')
        if (not isinstance(token,str) or not 10<=len(token)<=4096 or any(ord(char)<33 or ord(char)>126 for char in token)
                or isinstance(lifetime,bool) or not isinstance(lifetime,(int,float)) or not math.isfinite(lifetime)
                or not 60<=lifetime<=90000):
            raise FigmaError('connection_authorization_failed',400)
        new_refresh=result.get('refresh_token')
        if new_refresh is not None and (
                not isinstance(new_refresh,str) or not 10<=len(new_refresh)<=4096
                or any(ord(char)<33 or ord(char)>126 for char in new_refresh)):
            raise FigmaError('connection_authorization_failed',400)
        # Never leak tokens to the browser; the OAuth completion stores them server-side.
        return {'ok':True,'access_token':token,'refresh_token':new_refresh,'expires_in':lifetime}

    async def google_exchange(self,data):
        """Exchange a session-bound PKCE code directly from the Velia gateway."""
        settings=self.google_config()
        if not settings['configured']:raise FigmaError('connection_app_not_configured',503)
        code=data.get('code') if isinstance(data,dict) else None
        verifier=data.get('code_verifier') if isinstance(data,dict) else None
        if not isinstance(code,str) or not 1<=len(code)<=2000 or not isinstance(verifier,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43,128}',verifier):
            raise FigmaError('connection_invalid_callback')
        body={'grant_type':'authorization_code','code':code,'code_verifier':verifier,
              'client_id':settings['client_id'],'client_secret':os.environ['VELIA_GOOGLE_OAUTH_CLIENT_SECRET'],
              'redirect_uri':settings['redirect_uri']}
        return await self._google_token(body)

    async def google_refresh(self,refresh_token):
        """Refresh silently after a cold start; invalid grants require reconnect."""
        settings=self.google_config()
        if not settings['configured']:raise FigmaError('connection_app_not_configured',503)
        if not isinstance(refresh_token,str) or not 10<=len(refresh_token)<=4096:
            raise FigmaError('connection_authorization_revoked',409)
        body={'grant_type':'refresh_token','refresh_token':refresh_token,
              'client_id':settings['client_id'],'client_secret':os.environ['VELIA_GOOGLE_OAUTH_CLIENT_SECRET']}
        return await self._google_token(body,refresh=True)

    async def backend(self,action,data=None):
        if self.provider=='google':
            if action=='config':return self.google_config()
            if action=='begin':
                result=self.google_config()
                if not result['configured']:raise FigmaError('connection_app_not_configured',503)
                result['state']=data['state']
                return result
            if action=='token':return await self.google_exchange(data)
            raise FigmaError('connection_authorization_unavailable',503)
        status,result=await self.upstream('GET' if data is None else 'POST','/mobile-api/v1/workspace-oauth/'+self.provider+'/'+action,token=self.access.get(),data=data)
        if status!=200 or not result.get('ok'):raise FigmaError('connection_authorization_unavailable',503)
        return result
    async def start(self,owner,*,options=None):
        self.prune()
        if owner in self.pending and self.pending[owner]['started']>time.monotonic()-10 or owner not in self.pending and len(self.pending)>=256:
            raise FigmaError('connection_busy',429)
        shop=(options or {}).get('shop','')
        if self.provider=='shopify' and (not isinstance(shop,str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,61}\.myshopify\.com',shop)):
            raise FigmaError('connection_shop_required')
        state=('velia_workspace.' if self.provider=='google' else '')+secrets.token_urlsafe(32)
        flow={'state':state,'verifier':secrets.token_urlsafe(48),'expires':time.monotonic()+600,'started':time.monotonic(),'status':'starting','shop':shop}
        self.pending[owner]=flow
        try:
            settings=await self.backend('begin',{'shop':shop,'state':state})
            if self.pending.get(owner) is not flow:raise FigmaError('connection_authorization_cancelled',409)
            if not settings.get('configured'):raise FigmaError('connection_app_not_configured',503)
            state=settings['state'];flow['state']=state
            flow.update({'status':'pending','client_id':settings['client_id'],'redirect_uri':settings['redirect_uri'] if self.provider=='google' else self.return_callback})
            params={'client_id':flow['client_id'],'redirect_uri':flow['redirect_uri'],'response_type':'code','scope':settings['scope'],'state':state}
            if self.provider=='google':
                params.update({'code_challenge':base64.urlsafe_b64encode(hashlib.sha256(flow['verifier'].encode()).digest()).decode().rstrip('='),'code_challenge_method':'S256','prompt':'consent select_account','access_type':'offline'})
            origin='https://accounts.google.com/o/oauth2/v2/auth' if self.provider=='google' else 'https://'+shop+'/admin/oauth/authorize'
            return {'authorization_url':origin+'?'+urlencode(params)}
        except BaseException:
            if self.pending.get(owner) is flow:self.pending.pop(owner,None)
            raise
    async def complete(self,owner,state,code,*,callback_query=None):
        self.prune();flow=self.pending.get(owner)
        if not flow or flow['status']!='pending' or not isinstance(state,str) or not secrets.compare_digest(flow['state'],state) or not isinstance(code,str) or not 1<=len(code)<=2000:
            raise FigmaError('connection_invalid_callback')
        flow['status']='exchanging'
        try:
            pairs=callback_query or []
            if len({key for key,value in pairs})!=len(pairs):raise FigmaError('connection_invalid_callback')
            result=await self.backend('token',{'code':code,'code_verifier':flow['verifier'],'shop':flow['shop'],'state':state,'callback_query':dict(pairs)})
            if self.pending.get(owner) is not flow:raise FigmaError('connection_authorization_cancelled',409)
            lifetime=result.get('expires_in')
            if isinstance(lifetime,bool) or not isinstance(lifetime,(int,float)) or not math.isfinite(lifetime) or lifetime<60:raise FigmaError('connection_invalid_callback')
            paired=await self.bridge.connect(owner,result.get('access_token'),oauth_expires=time.time()+min(lifetime,3600 if self.provider=='google' else 86400),
                **({'refresh_token':result.get('refresh_token')} if self.provider=='google' else {}))
            connection=self.bridge.connections.get(owner)
            if self.pending.get(owner) is not flow:
                if connection and connection['id']==paired['connection_id']:self.bridge.connections.pop(owner,None)
                raise FigmaError('connection_authorization_cancelled',409)
            connection['shop']=flow['shop']
            return paired
        finally:
            if self.pending.get(owner) is flow:self.pending.pop(owner,None)
