"""A fixed action catalog; model plans are data, never executable code."""
import hashlib
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MODELS={'velia-flash','velia-quantum','velia-pro'}
TOOLS={
 'finance.report':('Финансовая сводка','read',{'query':'optional object: preset, period_start, period_end, project, base_currency','reserve_months':'optional integer 1..24'}),
 'crm.search':('Контакты и договорённости','read',{'query':'text to search contacts'}),
 'notebook.search':('Заметки и память','read',{'query':'text to search saved records'}),
 'flight.prepare':('Подобрать авиабилеты','read',{'origin':'departure city or IATA code','destination':'arrival city or IATA code','departure':'YYYY-MM-DD','return_date':'YYYY-MM-DD or null for one-way','adults':'integer 1..9','children':'integer 0..8','cabin':'economy|premium_economy|business|first','direct_only':'boolean','baggage':'unknown|personal|carry_on|checked','budget':'integer total or null','currency':'ISO currency code or null','airline':'optional carrier name or IATA airline code or null','airline_only':'optional boolean; true when carrier required','destination_country':'optional ISO 3166-1 alpha-2 country if traveller wants any destination airport in that country; otherwise null'}),
 'hotel.prepare':('Подобрать отели','read',{'city':'city or resort name','country_code':'ISO 3166-1 alpha-2 code','checkin':'YYYY-MM-DD','checkout':'YYYY-MM-DD','adults':'integer 1..8','children_ages':'list of exact ages 0..17, empty if none','rooms':'integer 1..8','budget':'total stay budget integer or null','currency':'ISO currency or null','min_stars':'integer 1..5 or null','min_rating':'guest rating 0..10 or null','free_cancel':'boolean, true only when required','hotel_name':'specific hotel name or null','amenities':'list of exact named required amenities, in English'}),
 'trip.prepare':('Спланировать поездку','read',{'flight':'object: origin,destination,departure,return_date,adults,children,cabin,direct_only,baggage,budget,currency,airline,airline_only,destination_country=null. Same trip budget/currency; round trip; destination equals city or exact airport in city','hotel':'object: city (English),country_code,checkin,checkout,adults,children_ages,rooms,budget,currency,min_stars,min_rating,free_cancel,hotel_name,amenities. checkout=return_date; checkin=departure or next day; matching party and budget/currency','budget':'total trip budget integer or null','currency':'ISO code or null if no budget','local_budget':'optional user-provided total for transfers, meals and activities or null, same currency','flex_days':'0..3, zero unless user explicitly asks for flexible dates','nearby_airports':'boolean, false unless user explicitly permits alternative airports','purpose':'leisure|business|mixed|unknown inferred from goal, never invent','language':'response language ISO code, e.g. ru/en/tr','guide':'boolean: true for tourism/leisure or mixed; false for business or unknown unless sightseeing requested'}),
 'flight.flex':('Сравнить даты и аэропорты','read',{'flight':'object: origin,destination,departure,return_date,adults,children,cabin,direct_only,baggage,budget,currency,airline,airline_only,destination_country','flex_days':'0..3, zero unless user explicitly asks for flexible dates','nearby_airports':'boolean, false unless user explicitly permits alternative airports'}),
 'city.guide':('Путеводитель по городу','read',{'city':'city name in English','country_code':'ISO 3166-1 alpha-2','checkin':'YYYY-MM-DD','checkout':'YYYY-MM-DD (after checkin, at most 30 nights)','language':'response language ISO code, optional'}),
 'local.places':('Найти местные заведения и услуги','read',{'city':'public city name, preferably English','country_code':'ISO 3166-1 alpha-2','categories':'list of restaurant|cafe|shop|supermarket|mall|department_store|plumber|electrician|locksmith|carpenter|hvac|cleaning|electronics_repair|car_repair|clinic|dentist|vet|laundry|hairdresser|pharmacy|bicycle_repair|shoemaker (max 6)','public_area':'optional public district or landmark name, not a home address; map handoff only','keyword':'optional requested cuisine, brand or type, local filter and map handoff only','language':'response language ISO code'}),
 'ground.transport':('Наземный транспорт','read',{'modes':'list of train|bus|rental_car|transit requested by user','origin':'public city/station/place only, no home addresses','destination':'public city/station/place or null only for rental city','origin_country':'ISO alpha-2','destination_country':'ISO alpha-2 or null if no destination','departure':'YYYY-MM-DD or null if not provided','return_date':'YYYY-MM-DD or null','language':'two-letter response language'}),
 'shopping.find':('Сравнить товары и цены','read',{'product':'exact literal product name explicitly in user goal','market':'country or public market literally named in goal','currency':'ISO currency or null','alternatives':'boolean true only if explicitly requested'}),
 'web.search':('Поиск открытых источников','read',{'query':'public search text'}),
 'calendar.list':('События календаря','read',{'time_min':'RFC3339 with offset','time_max':'RFC3339 with offset'}),
 'game.build':('Собрать браузерную игру','draft',{}),
 'text.draft':('Подготовить черновик','draft',{'instruction':'what to write using earlier step results'}),
 'document.export':('Создать файл','file',{'source_step':'earlier text.draft step id','format':'pdf|docx|pptx|xlsx','title':'file title'}),
 'notebook.save':('Сохранить в заметки','idempotent',{'source_step':'earlier text.draft step id','title':'note title'}),
 'calendar.create':('Создать событие','external',{'title':'event title','start':'RFC3339 with offset','end':'RFC3339 with offset','time_zone':'IANA time zone'}),
 'gmail.draft':('Создать черновик Gmail','external',{'to':'one exact email explicitly supplied in the goal','subject':'subject','source_step':'earlier text.draft step id'}),
 'review':('Согласовать результат','review',{'source_step':'earlier text.draft step id'}),
}

class MissionError(Exception):
    def __init__(self,code='mission_invalid_plan',status=400):
        self.code,self.status=code,status
        super().__init__(code)

def require(ok,code='mission_invalid_plan',status=400):
    if not ok:raise MissionError(code,status)

def text(value,limit):return isinstance(value,str) and 0<len(value.strip())<=limit

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def validate_plan(plan,goal):
    require(text(goal,6000))
    require(isinstance(plan,dict) and set(plan)=={'title','steps'} and text(plan['title'],160))
    steps=plan['steps'];require(isinstance(steps,list) and 1<=len(steps)<=8)
    known={};counts={}
    for step in steps:
        require(isinstance(step,dict) and set(step)=={'id','title','tool','arguments'})
        id,name,a=step['id'],step['tool'],step['arguments']
        require(isinstance(id,str) and re.fullmatch(r's[1-8]',id) and id not in known and text(step['title'],160))
        require(isinstance(name,str) and name in TOOLS and isinstance(a,dict))
        counts[name]=counts.get(name,0)+1
        if name=='finance.report':
            require(set(a)<={'query','reserve_months'})
            q=a.get('query',{});require(isinstance(q,dict) and set(q)<={'preset','period_start','period_end','project','base_currency','category'})
            require(all(text(v,160) for v in q.values()))
            require(type(a.get('reserve_months',6)) is int and 1<=a.get('reserve_months',6)<=24)
        elif name in {'crm.search','notebook.search','web.search'}:
            require(set(a)=={'query'} and text(a['query'],240))
        elif name=='flight.prepare':
            from desktop.flight_missions import validate_flight
            require(len(steps)==1,'mission_flight_invalid');validate_flight(a)
        elif name=='hotel.prepare':
            from desktop.hotel_missions import validate_hotel,wants_hotel
            require(len(steps)==1 and wants_hotel(goal),'mission_hotel_invalid');validate_hotel(a)
        elif name in {'trip.prepare','flight.flex','city.guide'}:
            from desktop.trip_missions import validate_trip,validate_flexible,validate_guide,wants_trip,wants_guide,flex_authority
            from desktop.flight_missions import wants_flight
            require(len(steps)==1,'mission_trip_invalid')
            if name=='trip.prepare':
                require(wants_trip(goal),'mission_trip_invalid');validate_trip(a,goal=goal)
            elif name=='flight.flex':
                require(wants_flight(goal) and any(flex_authority(goal)),'mission_trip_invalid');validate_flexible(a,goal=goal)
            else:
                require(wants_guide(goal),'mission_trip_invalid');validate_guide(a)
        elif name=='local.places':
            from desktop.local_places import validate_places,wants_places
            require(len(steps)==1 and wants_places(goal),'mission_places_invalid');validate_places(a)
        elif name=='ground.transport':
            from desktop.ground_transport import validate_ground
            require(len(steps)==1,'mission_ground_invalid');validate_ground(a,goal=goal)
        elif name=='shopping.find':
            from desktop.shopping_missions import validate_shopping
            require(len(steps)==1,'mission_shopping_invalid');validate_shopping(a,goal)
        elif name=='calendar.list':
            require(set(a)=={'time_min','time_max'} and all(text(v,60) for v in a.values()))
            from desktop.workspace_connections import calendar_window
            try:calendar_window(a,default=False)
            except Exception:raise MissionError('mission_calendar_invalid') from None
        elif name=='game.build':
            from desktop.game_missions import wants_game
            require(not a and len(steps)==1 and wants_game(goal))
        elif name=='text.draft':require(set(a)=={'instruction'} and text(a['instruction'],2000))
        elif name=='calendar.create':
            require(set(a)=={'title','start','end','time_zone'} and text(a['title'],300))
            from desktop.workspace_connections import calendar_create_payload
            try:calendar_create_payload(a)
            except Exception:raise MissionError('mission_calendar_invalid') from None
        else:
            fields={'document.export':{'source_step','format','title'},'notebook.save':{'source_step','title'},'gmail.draft':{'to','subject','source_step'},'review':{'source_step'}}[name]
            require(set(a)==fields and isinstance(a.get('source_step'),str) and known.get(a['source_step'])=='text.draft')
            if name=='document.export':require(a['format'] in {'pdf','docx','pptx','xlsx'} and text(a['title'],160))
            if name=='notebook.save':require(text(a['title'],160))
            if name=='gmail.draft':
                require(text(a['subject'],300) and '\r' not in a['subject'] and '\n' not in a['subject'])
                recipient=a['to'];require(isinstance(recipient,str) and len(recipient)<=320 and re.fullmatch(r'[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+',recipient),'mission_recipient_required')
                addresses=re.findall(r'[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;.!?]+',goal)
                require(any(recipient.casefold()==v.strip('"\'()').casefold() for v in addresses),'mission_recipient_required')
        known[id]=name
    require(counts.get('text.draft',0)<=2 and counts.get('document.export',0)<=3 and counts.get('web.search',0)<=1,'mission_step_limit')
    require(len(json.dumps(plan,ensure_ascii=False))<=10000)
    return plan

def timezone(value):
    require(text(value,80),'mission_invalid_timezone')
    try:ZoneInfo(value)
    except (ZoneInfoNotFoundError,ValueError):raise MissionError('mission_invalid_timezone') from None
    return value
