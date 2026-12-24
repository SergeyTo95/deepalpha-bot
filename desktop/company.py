"""VELIA company workspaces: account-targeted invitations and shared operations."""
import asyncio
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from aiohttp import web
from cryptography.fernet import Fernet
from base64 import urlsafe_b64encode

from desktop.mission_schema import MissionError, require
from desktop.company_web_agents import owner_action, add_public_routes
from desktop.company_work_agents import catalog as work_agent_catalog, begin as work_agent_begin, run_model as work_agent_model, dispatch_preview as work_agent_dispatch_preview, decisions as work_agent_decisions, workshop as work_agent_workshop
from velia_desktop_routes import AuthenticationUnavailable

LOG = logging.getLogger(__name__)
ROLES = {"owner", "manager", "member", "viewer"}
EDIT = {"owner", "manager", "member"}
ADMIN = {"owner", "manager"}
TEMPLATES = {
    "general", "florist", "cleaning", "carwash", "venture",
    "retail", "beauty", "repair", "logistics", "agency", "training", "software",
}
COMPANY_STARTER = {"id":"company_starter", "price_cents":1999, "currency":"USD",
                   "interval":"month", "seats":5}
COMPANY_BILLING_REF = re.compile(r"[A-Za-z0-9_-]{8,120}\Z")

KINDS = {"project", "task", "booking", "deal"}
STATES = {"todo", "doing", "done"}
CLIENT_STATES = {"lead","active","archived"}
CLIENT_KINDS = {"person","organization"}
MAX_CLIENTS = 240
MAX_EDITORIAL = 100
EDITORIAL_KINDS = {"post", "review", "announcement"}
EDITORIAL_CHANNELS = {"social", "telegram", "website", "reviews", "other"}
ACCOUNT = re.compile(r"[0-9a-f]{24}\Z")
ID = re.compile(r"[0-9a-f]{32}\Z")
MAX_MEMBERS = 40
MAX_RECORDS = 400
MAX_COMPANIES = 30
MAX_INVITES = 30
PAYMENT_CURRENCIES = {"TRY","USD","EUR","GBP","RUB","BYN","GEL","KZT","PLN","AED","UAH","JPY"}
PAYMENT_MAX_MINOR = 10**12
PAYMENT_MOVEMENT_MAX = 60
WALL_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z")
INVITE_TTL = 7 * 86400

CHAT_PAGE = 40
CHAT_BODY_LIMIT = 2000
CHAT_RATE_WINDOW = 20
CHAT_RATE_COUNT = 8
CHAT_CURSOR = re.compile(r"[1-9][0-9]{0,14}\Z")



# Industry metadata for the existing company record store. No new services or
# third-party code. Field/check indexes are append-only once a template ships.
INDUSTRY = {
    "general": ("project", "Рабочий проект", ("Цель","Результат","Приёмка"),
                ("Критерий результата","Следующая контрольная точка"),
                ("Критерии согласованы","Результат проверен","Следующий шаг записан")),
    "florist": ("booking", "Доставка букета", ("Заказ принят","Букет собран","Курьер выехал","Вручение подтверждено"),
                ("Состав и замены","Внутренняя отметка по доставке"),
                ("Подтверждены состав и окно доставки","Букет проверен","Получение подтверждено")),
    "cleaning": ("booking", "Выезд бригады", ("Выезд согласован","Бригада назначена","Уборка идёт","Объект принят"),
                 ("Зоны и объём работ","Инструкция бригаде без кодов доступа"),
                 ("Доступ и объём подтверждены","Работа проверена","Приёмка записана")),
    "carwash": ("booking", "Заказ автомойки", ("Запись","На посту","Контроль качества","Авто выдано"),
                ("Пакет услуг","Пост / зона работ"),
                ("Пакет услуг подтверждён","Контроль качества пройден","Выдача отмечена")),
    "venture": ("deal", "Инвестиционная сделка", ("Первичный отбор","Проверка материалов","Внутреннее обсуждение","Решение записано"),
                ("Раунд и направление","Документ или следующий вопрос (без секретов)"),
                ("Материалы собраны","Риски и вопросы записаны","Решение ответственного зафиксировано")),
    "retail": ("deal", "Клиентский заказ", ("Заказ принят","Комплектация","Готов к отправке","Передача подтверждена"),
               ("Внутренний номер заказа","Комплектация / способ выдачи"),
               ("Наличие проверено","Комплект сверён","Передача или отправка подтверждена")),
    "beauty": ("booking", "Визит клиента", ("Запись согласована","Мастер готов","Услуга выполнена","Визит закрыт"),
               ("Услуга и материалы","Рабочее место"),
               ("Услуга и время подтверждены","Место и материалы готовы","Итог визита отмечен")),
    "repair": ("booking", "Выезд мастера", ("Заявка подтверждена","Диагностика","Ремонт и проверка","Работа сдана"),
               ("Оборудование и симптом","Нужные детали / материалы"),
               ("Неисправность зафиксирована","Объём работ согласован","Исправность проверена")),
    "logistics": ("booking", "Рейс", ("Подача согласована","Погрузка","В пути","Груз сдан"),
                  ("Маршрут или номер рейса","Особенности груза и окна"),
                  ("Окна и исполнитель подтверждены","Груз и документы сверены","Сдача подтверждена")),
    "agency": ("project", "Клиентский проект", ("Бриф","Производство","Согласование","Материалы сданы"),
                ("Результат по брифу","Этап согласования / версия"),
                ("Бриф утверждён","Правки обработаны","Клиентская приёмка записана")),
    "training": ("booking", "Занятие", ("Урок запланирован","Материалы готовы","Урок проведён","Итог записан"),
                 ("Группа и тема","Материалы / следующее занятие"),
                 ("Материалы готовы","Посещение отмечено без списка персональных данных","Следующий шаг записан")),
    "software": ("project", "Подготовка релиза", ("Объём согласован","Разработка","Проверка релиза","Итог записан"),
                 ("Версия / область релиза","План проверки или отката"),
                 ("Критерии готовности согласованы","QA и план отката проверены","Результат релиза записан")),
}


def industry_config(template):
    kind, title, stages, fields, checks = INDUSTRY[template]
    return dict(kind=kind,title=title,stages=stages,fields=fields,checks=checks)


def industry_record(template, kind, data):
    config = industry_config(template)
    require(kind==config["kind"] and isinstance(data,dict)
            and set(data)=={"stage","fields","checks","blocker"}, "company_industry_invalid")
    stage = data["stage"]
    require(type(stage) is int and 0<=stage<len(config["stages"]), "company_industry_invalid")
    fields, checks = data["fields"], data["checks"]
    require(isinstance(fields,list) and len(fields)==len(config["fields"]) and
            isinstance(checks,list) and len(checks)==len(config["checks"]) and
            all(type(value) is bool for value in checks), "company_industry_invalid")
    blocker = clean(data["blocker"],240,True)
    require(stage<len(config["stages"])-1 or (all(checks) and not blocker),
            "company_industry_checklist",409)
    return dict(stage=stage,fields=[clean(value,160,True) for value in fields],
                checks=checks,blocker=blocker)


DEV_KINDS = {"feature", "bug", "debt"}
DEV_STAGES = {"review", "qa", "ready"}
DEV_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")
DEV_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
DEV_SHA = re.compile(r"[0-9a-f]{40}")
DEV_PR = re.compile(r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100})/pull/([1-9][0-9]{0,8})/?")
DEV_RAIL = re.compile(r"https://railway\.com/project/("+DEV_UUID.pattern+r")/service/("+DEV_UUID.pattern+r")\?environmentId=("+DEV_UUID.pattern+r")")
DEV_DEPLOYMENT_QUERY = """query Release($service: String!, $environment: String!) {
  serviceInstance(serviceId: $service, environmentId: $environment) {
    latestDeployment { id status meta }
  }
}"""


class _DevNoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def dev_provider_json(url, headers, payload=None):
    request = Request(url, headers={**headers, "User-Agent":"VELIA-Company-Release",
                                    "Accept-Encoding":"identity"}, data=payload)
    try:
        with build_opener(_DevNoRedirect()).open(request, timeout=3) as response:
            data = response.read(512 * 1024 + 1)
            return json.loads(data) if len(data) <= 512 * 1024 else None
    except (URLError, OSError, ValueError):
        return None


def dev_sources(config, pull_numbers, fetch=dev_provider_json):
    pulls = {}
    repo = config.get("repo")
    if repo:
        headers = {"Accept":"application/vnd.github+json"}
        if config.get("github_token"):
            headers["Authorization"] = "Bearer " + config["github_token"]
        for number in pull_numbers:
            data = fetch(f"https://api.github.com/repos/{repo}/pulls/{number}", headers)
            if not isinstance(data,dict) or data.get("number") != number:
                pulls[number] = {"status":"unavailable"}
                continue
            if data.get("merged") is True:
                sha = data.get("merge_commit_sha")
                pulls[number] = {"status":"merged","sha":sha if isinstance(sha,str) and DEV_SHA.fullmatch(sha) else None}
            elif data.get("merged") is False and data.get("state") in {"open","closed"}:
                pulls[number] = {"status":data["state"]}
            else:
                pulls[number] = {"status":"unavailable"}
    railway = {"status":"not_connected"}
    rail = config.get("rail")
    if rail:
        host = "https://backboard.railway.com/graphql/v2"
        headers = {"Content-Type":"application/json","Project-Access-Token":rail["token"]}
        def graphql(query, variables=None):
            result = fetch(host,headers,json.dumps({"query":query,"variables":variables or {}}).encode())
            return result.get("data") if isinstance(result,dict) and not result.get("errors") and isinstance(result.get("data"),dict) else {}
        scope = graphql("query { projectToken { projectId environmentId } }").get("projectToken")
        railway = {"status":"unavailable"}
        if isinstance(scope,dict) and scope.get("projectId")==rail["project"] and scope.get("environmentId")==rail["environment"]:
            instance = graphql(DEV_DEPLOYMENT_QUERY,{"service":rail["service"],"environment":rail["environment"]}).get("serviceInstance")
            dep = instance.get("latestDeployment") if isinstance(instance,dict) else None
            if isinstance(dep,dict):
                sha = dep["meta"].get("commitHash") if isinstance(dep.get("meta"),dict) else None
                status = dep.get("status")
                if isinstance(status,str) and status in {"SUCCESS","FAILED","CRASHED","BUILDING","DEPLOYING","INITIALIZING","WAITING","QUEUED","NEEDS_APPROVAL","SLEEPING","REMOVED","REMOVING","SKIPPED"}:
                    railway = {"status":status,"sha":sha if isinstance(sha,str) and DEV_SHA.fullmatch(sha) else None}
    return pulls, railway


def clean(value, size, allow_blank=False):
    require(isinstance(value, str) and len(value) <= size and not any(ord(c) < 32 and c not in "\n\t" for c in value), "company_invalid")
    value = value.strip()
    require(value or allow_blank, "company_invalid")
    return value


def choice(value, values):
    require(isinstance(value, str) and value in values, "company_invalid")
    return value


def utc_time(value):
    if value in (None, ""):
        return None
    require(isinstance(value, str) and len(value) <= 40 and "T" in value, "company_invalid_time")
    try:
        dt = datetime.fromisoformat(value)
        require(dt.utcoffset() is not None and 2000 <= dt.year < 2100, "company_invalid_time")
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError):
        raise MissionError("company_invalid_time", 400) from None


def working_days(value):
    if value is None:
        return None
    require(isinstance(value, dict) and len(value) <= 7, "company_schedule_invalid")
    result = {}
    for day, period in value.items():
        require(day in {"1","2","3","4","5","6","7"} and isinstance(period, dict)
                and set(period) == {"start","end"}, "company_schedule_invalid")
        start, end = period["start"], period["end"]
        require(isinstance(start,str) and isinstance(end,str) and WALL_CLOCK.fullmatch(start)
                and WALL_CLOCK.fullmatch(end) and start < end, "company_schedule_invalid")
        result[day] = {"start":start, "end":end}
    return result


def unique_local_instant(wall, zone):
    instants = set()
    for fold in (0, 1):
        utc = wall.replace(tzinfo=zone,fold=fold).astimezone(timezone.utc)
        if utc.astimezone(zone).replace(tzinfo=None) == wall:
            instants.add(utc)
    return next(iter(instants)) if len(instants) == 1 else None


def working_bounds(schedule, local_day, zone):
    by_day = schedule.get("days")
    period = by_day.get(str(local_day.isoweekday())) if by_day is not None else None
    if not period:
        return None
    def resolve(hm):
        hour, minute = map(int, hm.split(":"))
        wall = datetime(local_day.year, local_day.month, local_day.day, hour, minute)
        return unique_local_instant(wall, zone)
    lo, hi = resolve(period["start"]), resolve(period["end"])
    return (lo, hi) if lo and hi and lo < hi else None


def new_id():
    return secrets.token_hex(16)


class CompanyStore:
    def __init__(self, db, origin, *, clock=time.time):
        self.db, self.origin, self.clock = db, origin, clock
        self.key = hmac.digest(db.secret, b"velia-company-index-v1", "sha256")
        self.cipher = Fernet(urlsafe_b64encode(hmac.digest(db.secret, b"velia-company-doc-v1", "sha256")))

    def account(self, user):
        return hashlib.sha256((self.origin + ":" + str(user)).encode()).hexdigest()[:24]

    def identity(self, public_account):
        return hmac.new(self.key, public_account.encode(), "sha256").hexdigest()

    def invite_code(self, account):
        return hmac.new(self.key, ('invite:'+account).encode(), 'sha256').hexdigest()[:24]

    def encode(self, obj):
        raw = json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        require(len(raw) <= 2200000, "company_limit", 409)
        return self.cipher.encrypt(raw).decode()

    def decode(self, blob):
        return json.loads(self.cipher.decrypt(blob.encode()))

    @contextmanager
    def transaction(self, write=False):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if write and self.db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            try:
                yield cur
                if write:
                    conn.commit()
            except BaseException:
                conn.rollback()
                raise

    def q(self, cur, sql, *args):
        self.db.execute(cur, sql, args)

    def initialize(self):
        with self.transaction(True) as cur:
            if self.db.sqlite_path is None:
                cur.execute("SELECT pg_advisory_xact_lock(1648593031)")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_company_v1 (
                id TEXT PRIMARY KEY, encrypted TEXT NOT NULL)""")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_company_members_v1 (
                company TEXT NOT NULL, actor TEXT NOT NULL, PRIMARY KEY(company, actor))""")
            cur.execute("""CREATE INDEX IF NOT EXISTS velia_company_actor_v1
                ON velia_company_members_v1(actor, company)""")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_company_invites_v1 (
                id TEXT PRIMARY KEY, company TEXT NOT NULL, target TEXT NOT NULL, expires BIGINT NOT NULL)""")
            cur.execute("""CREATE INDEX IF NOT EXISTS velia_company_target_v1
                ON velia_company_invites_v1(target, expires)""")

    def initialize_starter(self):
        # Optional and independent: a billing migration must never stop Company.
        with self.transaction(True) as cur:
            if self.db.sqlite_path is None:
                cur.execute("SELECT pg_advisory_xact_lock(1648593034)")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_company_starter_events_v1 (
                kind TEXT NOT NULL CHECK (kind IN ('invoice','usage')),
                reference TEXT NOT NULL, company TEXT NOT NULL REFERENCES velia_company_v1(id),
                period_start BIGINT NOT NULL, amount BIGINT NOT NULL,
                PRIMARY KEY(kind,reference))""")

    def starter_active(self, doc):
        plan = doc.get("starter") or {}
        return plan.get("start",0)<=self.clock()<plan.get("end",0)

    def starter_view(self, doc, role):
        if role not in EDIT:
            return None
        active = self.starter_active(doc)
        retained=(doc.get("starter") or {}).get("available",0)
        view = {"active":active,"checkout_enabled":False,
                "available_credits":doc["starter"]["available"] if active else None,
                "retained_credits":retained if not active else None}
        if role in ADMIN:
            view.update(offer=COMPANY_STARTER,occupied_seats=len(doc["members"]),
                        period_end=doc["starter"]["end"] if active else None)
        return view

    def apply_verified_starter_period(self, cid, *, owner_account, receipt_ref, expected_product,
                                      provider_product, paid_minor, currency, period_start,
                                      period_end, allowance):
        """Internal only. Requires a provider-verified, final, company-bound paid invoice.
        Never accept this method's inputs from an HTTP/browser route. The caller
        must resolve owner, product and allowance from an immutable server intent.
        """
        require(isinstance(expected_product,str) and COMPANY_BILLING_REF.fullmatch(expected_product)
                and provider_product==expected_product and isinstance(receipt_ref,str)
                and COMPANY_BILLING_REF.fullmatch(receipt_ref)
                and type(paid_minor) is int and paid_minor==COMPANY_STARTER["price_cents"]
                and currency==COMPANY_STARTER["currency"],"company_billing_invoice")
        require(type(period_start) is int and type(period_end) is int and
                27*86400<=period_end-period_start<=32*86400 and period_start<=self.clock()<period_end
                and type(allowance) is int and 0<allowance<=100000,"company_billing_period")
        actor = self.identity(owner_account)
        with self.transaction(True) as cur:
            doc = self.read(cur,cid,lock=True,actor=actor)
            require(doc["members"].get(actor,{}).get("role")=="owner","company_forbidden",403)
            require(len(doc["members"])<=COMPANY_STARTER["seats"],"company_starter_seats",409)
            self.q(cur,"""INSERT INTO velia_company_starter_events_v1(kind,reference,company,period_start,amount)
                          VALUES('invoice',?,?,?,?) ON CONFLICT(kind,reference) DO NOTHING""",
                   receipt_ref,cid,period_start,allowance)
            if cur.rowcount!=1:
                self.q(cur,"""SELECT company,period_start,amount FROM velia_company_starter_events_v1
                              WHERE kind='invoice' AND reference=?""",receipt_ref)
                row = cur.fetchone()
                require(row and tuple(row)==(cid,period_start,allowance),"company_billing_conflict",409)
                return False
            require(period_start>=(doc.get("starter") or {}).get("end",0),"company_billing_conflict",409)
            # Verified paid balances carry into the next verified period.
            # The wallet remains isolated to this company and cannot be spent
            # while the subscription is inactive.
            retained=(doc.get("starter") or {}).get("available",0)
            require(type(retained) is int and retained>=0 and retained+allowance<=1_000_000_000,
                    "company_billing_balance",409)
            doc["starter"] = {"start":period_start,"end":period_end,"available":retained+allowance}
            self.save(cur,doc)
            return True

    def charge_starter(self, account, cid, *, usage_ref, credits):
        """Internal only, caller binds a trusted successful operation and cost."""
        require(isinstance(usage_ref,str) and COMPANY_BILLING_REF.fullmatch(usage_ref) and
                type(credits) is int and 0<credits<=100000, "company_billing_meter")
        actor = self.identity(account)
        with self.transaction(True) as cur:
            doc = self.read(cur,cid,lock=True,actor=actor)
            require(doc["members"].get(actor,{}).get("role") in EDIT,"company_forbidden",403)
            require(self.starter_active(doc),"company_billing_inactive",409)
            plan = doc["starter"]
            self.q(cur,"""INSERT INTO velia_company_starter_events_v1(kind,reference,company,period_start,amount)
                          VALUES('usage',?,?,?,?) ON CONFLICT(kind,reference) DO NOTHING""",
                   usage_ref,cid,plan["start"],credits)
            if cur.rowcount!=1:
                self.q(cur,"""SELECT company,period_start,amount FROM velia_company_starter_events_v1
                              WHERE kind='usage' AND reference=?""",usage_ref)
                row = cur.fetchone()
                require(row and tuple(row)==(cid,plan["start"],credits),"company_billing_conflict",409)
                return False
            require(credits<=plan["available"],"company_billing_insufficient",409)
            plan["available"]-=credits
            self.save(cur,doc)
            return True

    def initialize_chat(self):
        with self.transaction(True) as cur:
            if self.db.sqlite_path is None:
                cur.execute("SELECT pg_advisory_xact_lock(1648593032)")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_company_chat_v1 (
                company TEXT NOT NULL, seq BIGINT NOT NULL, actor TEXT NOT NULL, client_id TEXT NOT NULL,
                sent_at BIGINT NOT NULL, encrypted TEXT NOT NULL,
                PRIMARY KEY(company, seq), UNIQUE(company, actor, client_id))""")
            cur.execute("""CREATE INDEX IF NOT EXISTS velia_company_chat_actor_v1
                ON velia_company_chat_v1(company, actor, sent_at)""")

    @staticmethod
    def company(doc, actor):
        return {**{k:doc[k] for k in ("id", "name", "description", "template", "timezone")},
                "role":doc["members"][actor]["role"]}

    def read(self, cur, cid, *, lock=False, actor=None):
        locked = (" FOR SHARE" if lock == "share" else " FOR UPDATE") if lock and self.db.sqlite_path is None else ""
        if actor is None:  # acceptance already verified an account-targeted invite
            self.q(cur, "SELECT encrypted FROM velia_company_v1 WHERE id=?" + locked, cid)
        else:
            self.q(cur, """SELECT c.encrypted FROM velia_company_v1 c WHERE c.id=? AND EXISTS
                (SELECT 1 FROM velia_company_members_v1 m WHERE m.company=c.id AND m.actor=?)"""
                + locked, cid, actor)
        row = cur.fetchone()
        require(row, "company_not_found", 404)
        doc = self.decode(row[0])
        require(doc["id"] == cid, "company_unavailable", 503)
        return doc

    def save(self, cur, doc):
        self.q(cur, "UPDATE velia_company_v1 SET encrypted=? WHERE id=?", self.encode(doc), doc["id"])

    def list(self, account):
        actor = self.identity(account)
        code = self.invite_code(account)
        with self.transaction() as cur:
            self.q(cur, """SELECT c.encrypted FROM velia_company_members_v1 m
                JOIN velia_company_v1 c ON c.id=m.company WHERE m.actor=? ORDER BY c.id LIMIT 100""", actor)
            docs = [self.decode(row[0]) for row in cur.fetchall()]
            companies = [self.company(doc, actor) for doc in docs if actor in doc["members"]]
            companies.sort(key=lambda row:row["name"].casefold())
            self.q(cur, """SELECT i.id,c.encrypted FROM velia_company_invites_v1 i JOIN
                velia_company_v1 c ON c.id=i.company WHERE i.target=? AND i.expires>? ORDER BY i.expires DESC LIMIT 100""",
                self.identity(code), int(self.clock()))
            invites = []
            for invite_id, blob in cur.fetchall():
                doc = self.decode(blob)
                item = doc["invites"].get(invite_id)
                if item and item["target"] == code and item["expires"] > self.clock() and actor not in doc["members"]:
                    invites.append({"id":invite_id, "company_name":doc["name"], "role":item["role"], "expires":item["expires"]})
            return {"companies":companies, "invites":invites, "invite_code":code}

    def chat_list(self, account, cid, before=None, after=None):
        require(not (before is not None and after is not None), "company_chat_cursor")
        for cursor in (before, after):
            require(cursor is None or (isinstance(cursor, str) and CHAT_CURSOR.fullmatch(cursor)), "company_chat_cursor")
        actor = self.identity(account)
        with self.transaction() as cur:
            if self.db.sqlite_path is not None:
                cur.execute("BEGIN")
            doc = self.read(cur, cid, lock="share", actor=actor)
            require((doc["members"].get(actor) or {}).get("role") in EDIT, "company_forbidden", 403)
            fields = "SELECT seq,actor,encrypted FROM velia_company_chat_v1 WHERE company=?"
            if after is not None:
                self.q(cur, fields+" AND seq>? ORDER BY seq LIMIT ?", cid, int(after), CHAT_PAGE+1)
            elif before is not None:
                self.q(cur, fields+" AND seq<? ORDER BY seq DESC LIMIT ?", cid, int(before), CHAT_PAGE+1)
            else:
                self.q(cur, fields+" ORDER BY seq DESC LIMIT ?", cid, CHAT_PAGE+1)
            rows = cur.fetchall()
            limit = len(rows)>CHAT_PAGE
            items = [self.chat_item(seq, author, blob, actor, cid) for seq,author,blob in rows[:CHAT_PAGE]]
            return {"messages":items if after is not None else list(reversed(items)), "more":limit}

    def chat_item(self, seq, author, blob, actor, cid):
        obj = self.decode(blob)
        require(obj["company"] == cid and obj["seq"] == seq and obj["actor"] == author, "company_unavailable", 503)
        return {**{k:obj[k] for k in ("author","body","at")}, "seq":seq, "mine":author==actor}

    def chat_send(self, account, cid, data):
        client_id = data.get("client_id")
        require(isinstance(client_id,str) and ID.fullmatch(client_id), "company_chat_invalid")
        try:
            body = clean(data.get("body"), CHAT_BODY_LIMIT)
            body.encode("utf-8")
        except (UnicodeError, MissionError):
            raise MissionError("company_chat_invalid", 400) from None
        actor = self.identity(account)
        with self.transaction(True) as cur:
            doc = self.read(cur, cid, lock=True, actor=actor)
            member = doc["members"].get(actor)
            require(member and member["role"] in EDIT, "company_forbidden", 403)
            self.q(cur, """SELECT seq,encrypted FROM velia_company_chat_v1
                WHERE company=? AND actor=? AND client_id=?""", cid, actor, client_id)
            old = cur.fetchone()
            if old:
                message = self.chat_item(old[0], actor, old[1], actor, cid)
                require(message["body"] == body, "company_chat_conflict", 409)
                return {"message":message}
            now = int(self.clock())
            self.q(cur, """SELECT COUNT(*) FROM velia_company_chat_v1
                WHERE company=? AND actor=? AND sent_at>?""", cid, actor, now-CHAT_RATE_WINDOW)
            require(cur.fetchone()[0]<CHAT_RATE_COUNT, "company_chat_rate", 429)
            self.q(cur, "SELECT COALESCE(MAX(seq),0) FROM velia_company_chat_v1 WHERE company=?", cid)
            seq = cur.fetchone()[0]+1
            stamp = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")
            blob = self.encode({"company":cid,"seq":seq,"actor":actor,"author":member["name"],"body":body,"at":stamp})
            self.q(cur, """INSERT INTO velia_company_chat_v1
                (company,seq,actor,client_id,sent_at,encrypted) VALUES(?,?,?,?,?,?)""", cid,seq,actor,client_id,now,blob)
            return {"message":self.chat_item(seq,actor,blob,actor,cid)}

    def create(self, account, name, data):
        actor, cid = self.identity(account), new_id()
        company_name = clean(data.get("name"), 120)
        template = choice(data.get("template", "general"), TEMPLATES)
        zone = clean(data.get("timezone", "UTC"), 80)
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise MissionError("company_invalid_time", 400) from None
        doc = {"id":cid,"name":company_name,"template":template,"timezone":zone,
            "description":clean(data.get("description",""), 700, True),
            "members":{actor:{"id":new_id(),"name":name,"role":"owner","invite_key":self.identity(self.invite_code(account))}},"invites":{},"records":{},"audit":[]}
        self.audit(doc, name, "company.created")
        with self.transaction(True) as cur:
            if self.db.sqlite_path is None:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", (int(actor[:15],16),))
            self.q(cur, "SELECT COUNT(*) FROM velia_company_members_v1 WHERE actor=?", actor)
            require(cur.fetchone()[0] < MAX_COMPANIES, "company_limit", 409)
            self.q(cur, "INSERT INTO velia_company_v1(id,encrypted) VALUES(?,?)", cid, self.encode(doc))
            self.q(cur, "INSERT INTO velia_company_members_v1(company,actor) VALUES(?,?)", cid, actor)
        return {"company":self.company(doc, actor)}

    def audit(self, doc, name, action):
        doc["audit"].insert(0, {"name":name,"action":action,
                            "at":datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds")})
        del doc["audit"][100:]

    @staticmethod
    def payment_totals(payment):
        received = sum(e["amount_minor"] if e["kind"]=="receipt" else -e["amount_minor"]
                       for e in payment["events"])
        return {**payment, "received_minor":received, "open_minor":payment["expected_minor"]-received}

    def finance_view(self, doc):
        payments = {key:self.payment_totals(value) for key,value in doc.get("payments",{}).items()}
        summary = {}
        for payment in payments.values():
            values = summary.setdefault(payment["currency"], {"expected_minor":0,"received_minor":0,"open_minor":0})
            for key in values:
                values[key] += payment[key]
        return {"payments":payments,"payment_totals":summary}

    def edit_payment(self, doc, action, data, rid, name):
        require(doc["records"].get(rid), "company_record_not_found", 404)
        payments = doc.setdefault("payments", {})
        current = payments.get(rid)
        expected = data.get("revision")
        require(type(expected) is int and expected == (current["revision"] if current else 0),
                "company_conflict", 409)
        require(current or action=="payment.set", "company_payment_missing", 404)
        payment = current or {"revision":0,"expected_minor":0,"currency":"","events":[]}
        received = self.payment_totals(payment)["received_minor"]
        if action=="payment.set":
            currency = choice(data.get("currency"), PAYMENT_CURRENCIES)
            amount = data.get("amount_minor")
            require(type(amount) is int and 0 < amount <= PAYMENT_MAX_MINOR, "company_payment_amount")
            require(amount >= received, "company_payment_below_received", 409)
            require(not payment["events"] or payment["currency"]==currency, "company_payment_currency_locked", 409)
            require(payment.get("cost_minor") is None or payment["currency"]==currency,
                    "company_payment_currency_locked", 409)
            payment.update(currency=currency, expected_minor=amount)
        elif action=="payment.cost":
            cost = data.get("cost_minor")
            require("cost_minor" in data and (cost is None or type(cost) is int and 0 <= cost <= PAYMENT_MAX_MINOR),
                    "company_payment_amount")
            payment["cost_minor"] = cost
        else:
            # Reserve room for reversing every receipt, even at the movement limit.
            events = payment["events"]
            if action=="payment.receipt":
                require(sum(e["kind"]=="receipt" for e in events) < PAYMENT_MOVEMENT_MAX, "company_limit", 409)
                amount = data.get("amount_minor")
                require(type(amount) is int and 0 < amount <= PAYMENT_MAX_MINOR, "company_payment_amount")
                require(amount <= payment["expected_minor"]-received, "company_payment_exceeds_open", 409)
                event = {"kind":"receipt","amount_minor":amount}
            else:
                ref = data.get("movement_id")
                require(isinstance(ref,str) and ID.fullmatch(ref), "company_payment_missing", 404)
                original = next((e for e in events if e["id"]==ref and e["kind"]=="receipt"),None)
                require(original, "company_payment_missing", 404)
                require(not any(e.get("receipt_id")==ref for e in events), "company_payment_already_reversed", 409)
                event = {"kind":"reversal","receipt_id":ref,"amount_minor":original["amount_minor"]}
            events.append({**event,"id":new_id(),"name":name,
                           "at":datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds")})
        payment["revision"] += 1
        payments[rid] = payment
        return self.payment_totals(payment)

    @staticmethod
    def record_view(row, member):
        private = {"assignment_notice","help","work_reply","work_steps","completed_at","deadline_request","deadline_result","work_review"}
        visible = {k:v for k,v in row.items() if k not in private and k!="workshop_track" and (k not in {"dev","industry"} or member["role"] in EDIT)}
        if member["role"] in ADMIN or (member["role"] in EDIT and row.get("assignee")==member["id"]):
            visible.update({k:row[k] for k in private if row.get(k)})
        return visible

    def work_action(self, doc, member, data, rid):
        row = doc["records"].get(rid)
        require(row, "company_record_not_found", 404)
        role = member["role"]
        assigned = row.get("assignee")==member["id"] and role in EDIT
        change = choice(data.get("change"), {"start","finish","help","clear","reply","steps","step","deadline","deadline_cancel","deadline_accept","deadline_decline","review_send","review_accept","review_return"})
        if change in {"reply","deadline_accept","deadline_decline","review_accept","review_return"}:
            require(role in ADMIN, "company_forbidden", 403)
        else:
            require(assigned or (change=="clear" and role in ADMIN), "company_forbidden", 403)
        require(type(data.get("revision")) is int and data["revision"]==row["revision"],
                "company_conflict", 409)
        require(row["status"]!="done", "company_work_state", 409)
        if change.startswith("review_"):
            require(row["kind"]=="task" and row.get("review_required") and any(
                m["id"]==row.get("assignee") and m["role"] in EDIT for m in doc["members"].values()),
                "company_review_state", 409)
            review = row.get("work_review") or {}
            stamp = datetime.fromtimestamp(self.clock(),timezone.utc).isoformat(timespec="seconds")
            if change=="review_send":
                require(review.get("state") in {None,"returned"} and not row.get("help"), "company_review_state", 409)
                row["work_review"] = {"state":"pending","result":clean(data.get("note"),600),"at":stamp}
            else:
                require(review.get("state")=="pending", "company_review_state", 409)
                approved = change=="review_accept"
                require(not approved or not row.get("help"), "company_review_state", 409)
                review.update(state="approved" if approved else "returned", reviewed_at=stamp, by=member["name"],
                              feedback=clean(data.get("note",""),500,approved))
                if approved:
                    row.update(status="done",completed_at=stamp)
                    for key in ("help","work_reply","deadline_request","deadline_result"):
                        row.pop(key,None)
            row["revision"] += 1
            return self.record_view(row,member),"work."+change
        if change.startswith("deadline"):
            require(row["kind"]=="task" and row.get("due_at") and row.get("assignee"),
                    "company_deadline_state", 409)
            stamp = datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds")
            pending = row.get("deadline_request")
            if change=="deadline":
                require(not pending, "company_deadline_state", 409)
                proposed = utc_time(data.get("due_at"))
                require(proposed and proposed!=row["due_at"] and
                        datetime.fromisoformat(proposed).timestamp()>self.clock(), "company_deadline_time")
                row["deadline_request"] = {"old":row["due_at"],"proposed":proposed,"note":clean(data.get("note"),400),
                                           "at":stamp}
                row.pop("deadline_result", None)
            else:
                require(pending and pending["old"]==row["due_at"], "company_deadline_state", 409)
                if change=="deadline_accept":
                    require(datetime.fromisoformat(pending["proposed"]).timestamp()>self.clock(), "company_deadline_time")
                    row["due_at"] = pending["proposed"]
                if change!="deadline_cancel":
                    row["deadline_result"] = {"accepted":change=="deadline_accept",
                                               "proposed":pending["proposed"],"by":member["name"],
                                               "note":clean(data.get("note",""),400,True),"at":stamp}
                row.pop("deadline_request")
            row["revision"] += 1
            return self.record_view(row,member),"work."+change
        if change=="start":
            require(row["kind"]=="task" and row["status"]=="todo", "company_work_state", 409)
            row["status"] = "doing"
        elif change=="finish":
            require(row["kind"]=="task" and not row.get("help") and not row.get("review_required"), "company_work_state", 409)
            row["status"] = "done"
            row["completed_at"] = datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds")
            row.pop("work_reply", None)
            row.pop("deadline_request", None)
            row.pop("deadline_result", None)
        elif change=="help":
            note = clean(data.get("note"),400)
            row.pop("work_reply", None)
            row["help"] = {"note":note,
                           "at":datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds")}
        elif change=="steps":
            require(row["kind"]=="task" and not row.get("work_steps"), "company_work_state", 409)
            values = data.get("steps")
            require(isinstance(values,list) and 1<=len(values)<=6, "company_invalid")
            texts = [clean(x,150) for x in values]
            require(all(not any(ord(c)<32 for c in t) for t in texts)
                    and len({t.casefold() for t in texts})==len(texts), "company_invalid")
            row["work_steps"] = [{"text":t,"done":False} for t in texts]
        elif change=="step":
            values = row.get("work_steps", [])
            require(row["kind"]=="task", "company_work_state", 409)
            index, done = data.get("index"),data.get("done")
            require(type(index) is int and 0<=index<len(values) and type(done) is bool, "company_invalid")
            values[index]["done"] = done
        elif change=="reply":
            require(row.get("help") and any(m["id"]==row.get("assignee") and m["role"] in EDIT
                       for m in doc["members"].values()), "company_work_state", 409)
            close = data.get("close", False)
            require(type(close) is bool, "company_invalid")
            row["work_reply"] = {"note":clean(data.get("note"),500), "by":member["name"],
                                 "at":datetime.fromtimestamp(self.clock(),timezone.utc).isoformat(timespec="seconds")}
            if close:
                row.pop("help")
        else:
            require(row.get("help"), "company_work_state", 409)
            row.pop("help")
        row["revision"] += 1
        return self.record_view(row, member), "work."+change

    def view(self, account, cid, brief=False):
        actor = self.identity(account)
        with self.transaction() as cur:
            doc = self.read(cur, cid, actor=actor)
            require(actor in doc["members"], "company_not_found", 404)
            company = self.company(doc, actor)
            records = [self.record_view(row, doc["members"][actor]) for row in doc["records"].values()]
            if brief:
                zone = ZoneInfo(doc["timezone"])
                day = datetime.fromtimestamp(self.clock(), zone).date()
                pending = [row for row in records if row["status"] != "done"]
                def date(row):
                    return datetime.fromisoformat(row["due_at"]).astimezone(zone).date()
                today = sorted((r for r in pending if r["due_at"] and date(r) == day), key=lambda r:r["due_at"])
                decisions = [r for r in pending if (r["due_at"] and date(r) < day) or
                             (not r["assignee"] and r["kind"] in {"task","booking"})]
                return {"brief":{"today":today,"decisions":decisions,
                         "active_projects":[r for r in pending if r["kind"]=="project"],
                         "stats":{"active":len(pending),"done":len(records)-len(pending),"members":len(doc["members"])}}}
            clients = [self.client_view(c, company["role"]) for c in doc.get("clients",{}).values()]
            return {"company":company, "starter":self.starter_view(doc,company["role"]), "development":self.dev_view(doc,company["role"]), "industry":industry_config(doc["template"]) if company["role"] in EDIT else None, "member_id":doc["members"][actor]["id"], "records":records, "clients":clients, "schedules":doc.get("schedules",{}), "members":[{k:m[k] for k in ("id","name","role")} for m in doc["members"].values()],
                    "audit":[e for e in doc["audit"] if company["role"] in ADMIN or
                             (not e["action"].startswith("payment.") and
                              (company["role"] in EDIT or not e["action"].startswith("editorial.")) and
                              not e["action"].startswith("work."))],
                    **(self.finance_view(doc) if company["role"] in ADMIN else {}),
                    "invites":[{**i,"id":key} for key,i in doc["invites"].items()
                         if i["expires"] > self.clock()] if company["role"] in ADMIN else []}

    @staticmethod
    def dev_view(doc, role):
        cfg = doc.get("development", {})
        if role not in EDIT:
            return {}
        visible = {"enabled": bool(cfg.get("enabled") or doc["template"]=="software")}
        if role in ADMIN:
            visible.update(repo=cfg.get("repo"), github_auth=bool(cfg.get("github_token")),
                           railway=cfg.get("rail_url"))
        return visible

    def set_dev(self, doc, data):
        cfg = doc.setdefault("development", {})
        cfg["enabled"] = True
        repo = data.get("repo", "")
        rail_url = data.get("railway", "")
        require(isinstance(repo,str) and (not repo or DEV_REPO.fullmatch(repo)) and
                isinstance(rail_url,str) and (not rail_url or DEV_RAIL.fullmatch(rail_url)), "company_dev_invalid")
        if repo:
            require(repo.split("/")[1] not in {".",".."},"company_dev_invalid")
        if cfg.get("repo") != (repo or None):
            cfg.pop("github_token",None)
        cfg["repo"] = repo or None
        gh = data.get("github_token","")
        require(isinstance(gh,str) and (not gh or (repo and re.fullmatch(r"github_pat_[A-Za-z0-9_]{20,250}",gh))),
                "company_dev_invalid")
        if gh:
            cfg["github_token"] = gh
        if data.get("remove_github_token") is True:
            cfg.pop("github_token",None)
        rt = data.get("railway_token","")
        require(isinstance(rt,str) and (not rt or (rail_url and re.fullmatch(r"[A-Za-z0-9_-]{24,180}",rt))),
                "company_dev_invalid")
        rail = DEV_RAIL.fullmatch(rail_url)
        if rail:
            if not rt and cfg.get("rail_url")==rail_url:
                rt = (cfg.get("rail") or {}).get("token","")
            require(rt,"company_dev_invalid")
            project, service, env = rail.groups()
            cfg["rail"] = dict(project=project,service=service,environment=env,token=rt)
        else:
            cfg.pop("rail",None)
        cfg["rail_url"] = rail_url or None
        cfg["revision"] = cfg.get("revision",0)+1
        return self.dev_view(doc,"owner")

    def dev_brief(self, account, cid, project_id=None, fetch=dev_provider_json):
        actor = self.identity(account)
        def take():
            with self.transaction() as cur:
                doc = self.read(cur,cid,actor=actor)
                m = doc["members"].get(actor)
                require(m,"company_not_found",404)
                require(m["role"] in ADMIN,"company_forbidden",403)
                cfg = doc.get("development",{})
                require(cfg.get("enabled") or doc["template"]=="software","company_dev_invalid",409)
                if project_id is not None:
                    require(isinstance(project_id,str) and ID.fullmatch(project_id) and
                            doc["records"].get(project_id,{}).get("kind")=="project","company_project_invalid")
                return cfg, [r for r in doc["records"].values()
                             if project_id is None or r.get("project_id")==project_id]
        cfg, rows = take()
        def number(r):
            match = DEV_PR.fullmatch((r.get("dev") or {}).get("pr",""))
            return int(match[2]) if match and match[1].lower()==(cfg.get("repo") or "").lower() else None
        dev_rows = [r for r in rows if r.get("dev")]
        numbers = list(dict.fromkeys(n for r in reversed(dev_rows) if (n:=number(r)) is not None))[:4]
        pulls, rail = dev_sources(cfg,numbers,fetch)
        new_cfg, latest = take()
        require(new_cfg.get("revision")==cfg.get("revision"),"company_conflict",409)
        # Data may change while providers are responding. Never return stale task details.
        result = {}
        for r in latest:
            n = number(r)
            pr = pulls.get(n,{"status":"not_checked"}) if n is not None else {"status":"not_connected"}
            if not (r.get("dev") or {}).get("pr"):
                continue
            same = bool(pr.get("sha") and pr["sha"]==rail.get("sha"))
            result[r["id"]] = {"pr":pr["status"],"deployment":
                "released" if same and rail["status"]=="SUCCESS" else
                "failed" if same and rail["status"] in {"FAILED","CRASHED"} else
                "pending" if same and rail["status"] in {"BUILDING","DEPLOYING","INITIALIZING","WAITING","QUEUED","NEEDS_APPROVAL"} else
                "unverified"}
        return {"release":{"records":result,"railway":rail["status"]}}

    def booking_preview(self, account, cid, data):
        """Suggest an internal gap, not an employee's external availability."""
        packet = self.view(account, cid)
        require(packet["company"]["role"] in EDIT, "company_forbidden", 403)
        start_at = utc_time(data.get("due_at"))
        require(start_at, "company_invalid_time")
        start = datetime.fromisoformat(start_at)
        duration = data.get("duration_min", 60)
        require(type(duration) is int and 5 <= duration <= 720, "company_invalid_time")
        wanted = data.get("assignee") or None
        people = [p for p in packet["members"] if p["role"] in EDIT]
        if wanted is not None:
            people = [p for p in people if p["id"] == wanted]
            require(people, "company_assignee_invalid")
        zone = ZoneInfo(packet["company"]["timezone"])
        selected_day = start.astimezone(zone).date()
        schedules = packet["schedules"]
        any_configured = any(p["role"] in EDIT and schedules.get(p["id"],{}).get("days") is not None
                             for p in packet["members"])
        bounds = {}
        if any_configured:
            configured = [p for p in people if schedules.get(p["id"],{}).get("days") is not None]
            if not configured:
                return {"suggestion":None,"schedule_mode":"working_hours","reason":"schedule_missing"}
            for p in configured:
                time_range = working_bounds(schedules[p["id"]], selected_day, zone)
                if time_range:
                    bounds[p["id"]] = time_range
            people = [p for p in configured if p["id"] in bounds]
        schedule_mode = "working_hours" if any_configured else "bookings_only"
        step, span = timedelta(minutes=15), timedelta(minutes=duration)
        deadline = start + timedelta(hours=4)
        ignore = data.get("booking_id")
        if ignore is not None:
            require(isinstance(ignore,str) and any(r["id"] == ignore and r["kind"] == "booking" for r in packet["records"]),
                    "company_record_not_found", 404)
        busy = {p["id"]:[] for p in people}
        for row in packet["records"]:
            if row["id"] != ignore and row["kind"] == "booking" and row["status"] == "doing" and row["due_at"] and row["assignee"] in busy:
                first = datetime.fromisoformat(row["due_at"])
                busy[row["assignee"]].append((first,first + timedelta(minutes=row["duration_min"])))
        slot = start
        while slot + span <= deadline and (slot + span).astimezone(zone).date() == start.astimezone(zone).date():
            end_slot = slot + span
            start_wall, end_wall = slot.astimezone(zone), end_slot.astimezone(zone)
            clear_time = (unique_local_instant(start_wall.replace(tzinfo=None),zone) == slot
                          and unique_local_instant(end_wall.replace(tzinfo=None),zone) == end_slot)
            if clear_time:
                for p in people:
                    switch = bounds.get(p["id"])
                    if switch and not (switch[0] <= slot and end_slot <= switch[1]):
                        continue
                    if all(slot >= end or end_slot <= first for first,end in busy[p["id"]]):
                        return {"schedule_mode":schedule_mode,
                                "suggestion":{"assignee":p["id"],"name":p["name"],
                                "due_at":slot.isoformat(timespec="seconds"),"duration_min":duration}}
            slot += step
        return {"suggestion":None,"schedule_mode":schedule_mode}


    def accept(self, account, name, invite_id):
        actor = self.identity(account)
        code = self.invite_code(account)
        invite_key = self.identity(code)
        with self.transaction(True) as cur:
            # Capacity is serialized across different companies for the same target.
            if self.db.sqlite_path is None:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", (int(actor[:15],16),))
            self.q(cur, "SELECT company FROM velia_company_invites_v1 WHERE id=? AND target=? AND expires>?",
                   invite_id, invite_key, int(self.clock()))
            row = cur.fetchone()
            require(row, "company_invite_invalid", 404)
            doc = self.read(cur, row[0], lock=True)
            invite = doc["invites"].get(invite_id)
            require(invite and invite["target"] == code and invite["expires"] > self.clock(),
                    "company_invite_invalid", 404)
            if actor not in doc["members"]:
                require(not self.starter_active(doc) or len(doc["members"])<COMPANY_STARTER["seats"],
                        "company_starter_seats",409)
                self.q(cur, "SELECT COUNT(*) FROM velia_company_members_v1 WHERE actor=?", actor)
                require(cur.fetchone()[0] < MAX_COMPANIES and len(doc["members"]) < MAX_MEMBERS, "company_limit", 409)
                doc["members"][actor] = {"id":new_id(),"name":name,"role":invite["role"],"invite_key":invite_key}
                self.q(cur, "INSERT INTO velia_company_members_v1(company,actor) VALUES(?,?)", doc["id"], actor)
                self.audit(doc, name, "invite.accepted")
            del doc["invites"][invite_id]
            self.q(cur, "DELETE FROM velia_company_invites_v1 WHERE id=?", invite_id)
            self.save(cur, doc)
            return {"company":self.company(doc, actor)}

    def add_plan(self, doc, actor, data):
        token = data.get("plan_id")
        tasks = data.get("tasks")
        require(isinstance(token, str) and ID.fullmatch(token), "company_invalid")
        require(isinstance(tasks, list) and 1 <= len(tasks) <= 6, "company_invalid")
        require(all(isinstance(task, dict) and set(task) == {"title","assignee","due_at","project_id"}
                    for task in tasks), "company_invalid")
        digest = hashlib.sha256(json.dumps(tasks, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        plans = doc.setdefault("plans", {})
        key = actor + ":" + token
        if key in plans:
            require(plans[key]["digest"] == digest, "company_conflict", 409)
            return plans[key]["ids"], True
        require(len(doc["records"]) + len(tasks) <= MAX_RECORDS, "company_limit", 409)
        titles = [clean(task["title"], 150).casefold() for task in tasks]
        require(len(set(titles)) == len(titles), "company_plan_duplicate")
        editors = {m["id"] for m in doc["members"].values() if m["role"] in EDIT}
        for task in tasks:
            assignee = task["assignee"]
            require(assignee is None or isinstance(assignee, str) and assignee in editors,
                    "company_assignee_invalid")
        ids = [self.record(doc, {**task,"kind":"task","status":"todo"})["id"] for task in tasks]
        plans[key] = {"digest":digest,"ids":ids}
        return ids, False

    def record(self, doc, data, rid=None, role=None, member_id=None):
        old = doc["records"].get(rid) if rid else None
        if rid:
            require(old, "company_record_not_found", 404)
            require(type(data.get("revision")) is int and old["revision"] == data["revision"], "company_conflict", 409)
        require(old or len(doc["records"]) < MAX_RECORDS, "company_limit", 409)
        row = old or {"id":new_id(),"kind":choice(data.get("kind"), KINDS),"revision":0}
        title = clean(data.get("title", row.get("title")), 150)
        detail = clean(data.get("detail", row.get("detail", "")), 2000, True)
        status = choice(data.get("status", row.get("status","todo")), STATES)
        assignee = data.get("assignee", row.get("assignee"))
        if assignee == "":
            assignee = None
        require(assignee is None or (isinstance(assignee,str) and
            any(x["id"] == assignee for x in doc["members"].values())), "company_assignee_invalid")
        review_required = data.get("review_required",row.get("review_required",False))
        require(type(review_required) is bool and (not review_required or row["kind"]=="task"), "company_invalid")
        if review_required!=row.get("review_required",False):
            require(role in ADMIN, "company_forbidden", 403)
            require((row.get("work_review") or {}).get("state")!="pending", "company_review_state", 409)
        if review_required and row.get("status")!="done":
            require(status!="done", "company_review_state", 409)
        if (row.get("work_review") or {}).get("state")=="pending" and role not in ADMIN:
            require(assignee==row.get("assignee"), "company_review_state", 409)
        project_id = data.get("project_id", row.get("project_id")) or None
        if project_id is not None:
            require(isinstance(project_id, str) and row["kind"] != "project"
                    and doc["records"].get(project_id, {}).get("kind") == "project",
                    "company_project_invalid")
        client_id = data.get("client_id", row.get("client_id"))
        if client_id == "":
            client_id = None
        if client_id is not None:
            require(isinstance(client_id,str), "company_client_invalid")
            client = doc.get("clients",{}).get(client_id)
            require(client and (client["status"] != "archived" or client_id == row.get("client_id")),
                    "company_client_invalid")
        due = utc_time(data.get("due_at", row.get("due_at")))
        if row.get("deadline_request") and role is not None and role not in ADMIN:
            require(due==row.get("due_at") and assignee==row.get("assignee"), "company_deadline_state", 409)
        duration = None
        if row["kind"] == "booking":
            duration = data.get("duration_min", row.get("duration_min", 60))
            require(type(duration) is int and 5 <= duration <= 720, "company_invalid_time")
            if status == "doing":
                require(due and assignee, "company_booking_assignment", 409)
                start = datetime.fromisoformat(due)
                end = start + timedelta(minutes=duration)
                for other in doc["records"].values():
                    if (other["id"] != row["id"] and other["kind"] == "booking" and other["status"] == "doing"
                            and other["assignee"] == assignee and other["due_at"]):
                        other_start = datetime.fromisoformat(other["due_at"])
                        other_end = other_start + timedelta(minutes=other["duration_min"])
                        require(start >= other_end or other_start >= end, "company_booking_conflict", 409)
        saved = {**row,"title":title,"detail":detail,"status":status,"assignee":assignee,"due_at":due,
                 "duration_min":duration,"project_id":project_id,"client_id":client_id,"revision":row["revision"]+1,"review_required":review_required}
        if "industry" in data:
            payload = data["industry"]
            if payload != row.get("industry"):
                require(not old or role in ADMIN or (member_id and member_id==row.get("assignee")),
                        "company_forbidden",403)
                saved["industry"] = industry_record(doc["template"],row["kind"],payload)
        if "dev" in data:
            dev = data["dev"]
            previous = row.get("dev")
            if dev != previous:
                require(not old or role in ADMIN or (member_id and member_id==row.get("assignee")),
                        "company_forbidden",403)
                require(row["kind"]=="task" and (doc["template"]=="software" or doc.get("development",{}).get("enabled"))
                        and isinstance(dev,dict) and set(dev)=={"kind","stage","blocker","pr"}, "company_dev_invalid")
                dkind = choice(dev["kind"],DEV_KINDS)
                stage = choice(dev["stage"],DEV_STAGES|{""})
                blocker = clean(dev["blocker"],240,True)
                pr = dev["pr"]
                require(isinstance(pr,str) and (not pr or DEV_PR.fullmatch(pr)), "company_dev_invalid")
                saved["dev"] = dict(kind=dkind,stage=stage,blocker=blocker,pr=pr)
        if status=="done" and (not old or old.get("status")!="done"):
            saved["completed_at"] = datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds")
        elif status!="done":
            saved.pop("completed_at", None)
        if status=="done" or assignee!=row.get("assignee"):
            saved.pop("help", None)
            saved.pop("work_reply", None)
        if status=="done" or assignee!=row.get("assignee") or due!=row.get("due_at"):
            saved.pop("deadline_request", None)
            saved.pop("deadline_result", None)
        if not review_required or assignee!=row.get("assignee") or (row.get("status")=="done" and status!="done"):
            saved.pop("work_review", None)
        if assignee!=row.get("assignee"):
            if saved.get("workshop_track")=="sop":
                saved["work_steps"]=[{"text":step["text"],"done":False} for step in saved.get("work_steps",[])]
            else:
                saved.pop("work_steps", None)
            saved.pop("assignment_notice", None)
            if assignee and saved["kind"] == "task" and status != "done":
                saved["assignment_notice"] = {
                    "at": datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds"),
                    "revision": saved["revision"],
                }
        doc["records"][saved["id"]] = saved
        return saved

    @staticmethod
    def client_view(client, role):
        # Never deliver contact fields to a read-only observer.
        return client if role in EDIT else {k:client[k] for k in ("id","name","kind","status")}

    def edit_client(self, doc, data, client_id, role):
        clients = doc.setdefault("clients", {})
        existing = clients.get(client_id) if client_id else None
        if client_id:
            require(existing, "company_client_not_found", 404)
            require(type(data.get("revision")) is int and existing["revision"] == data["revision"],
                    "company_conflict", 409)
        require(existing or len(clients) < MAX_CLIENTS, "company_limit", 409)
        old = existing or {"id":new_id(),"revision":0}
        status = choice(data.get("status",old.get("status","lead")), CLIENT_STATES)
        if (old.get("status") == "archived") != (status == "archived"):
            require(role in ADMIN, "company_forbidden", 403)
        values = {"id":old["id"],"revision":old["revision"]+1,"status":status,
                  "name":clean(data.get("name",old.get("name")),150),
                  "kind":choice(data.get("kind",old.get("kind","person")),CLIENT_KINDS),
                  "contact":clean(data.get("contact",old.get("contact","")),200,True),
                  "note":clean(data.get("note",old.get("note","")),1000,True)}
        clients[values["id"]] = values
        return values

    def editorial(self, account, cid):
        actor = self.identity(account)
        with self.transaction() as cur:
            doc = self.read(cur, cid, actor=actor)
            member = doc["members"].get(actor)
            require(member, "company_not_found", 404)
            return {"drafts":[r for r in doc.get("editorial",{}).values()
                              if member["role"] in EDIT or r["state"]=="approved"]}

    def edit_editorial(self, doc, role, actor, name, data, item_id):
        require(role in EDIT, "company_forbidden", 403)
        entries = doc.setdefault("editorial", {})
        change = data.get("change") if item_id else "create"
        row = entries.get(item_id) if item_id else None
        if item_id:
            require(row, "company_editorial_missing", 404)
            require(type(data.get("revision")) is int and row["revision"]==data["revision"], "company_conflict", 409)
        if (change=="create" and not item_id) or (change=="edit" and item_id):
            day = data.get("day") or None
            if day is not None:
                require(isinstance(day,str) and re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}",day), "company_invalid")
                require(datetime.strptime(day,"%Y-%m-%d").date().isoformat()==day, "company_invalid")
            fields = {"kind":choice(data.get("kind"),EDITORIAL_KINDS),
                      "channel":choice(data.get("channel"),EDITORIAL_CHANNELS),
                      "title":clean(data.get("title"),120), "body":clean(data.get("body"),2000), "day":day}
            if item_id:
                require(row["state"] in {"draft","review"}, "company_editorial_state", 409)
                row.update(fields, state="draft")
            else:
                token = data.get("draft_id")
                require(isinstance(token,str) and ID.fullmatch(token), "company_invalid")
                key = hmac.new(self.identity(actor).encode(), token.encode(), hashlib.sha256).hexdigest()[:32]
                prior = entries.get(key)
                if prior:
                    require(prior["state"]=="draft" and all(prior[k]==v for k,v in fields.items()), "company_conflict", 409)
                    return prior, None
                require(len(entries)<MAX_EDITORIAL, "company_limit", 409)
                row = {"id":key,"state":"draft","revision":0,**fields}
                entries[key] = row
        elif item_id and change=="review":
            require(row["state"]=="draft", "company_editorial_state", 409)
            row["state"]="review"
        elif item_id and change in ("approve","return"):
            require(role in ADMIN, "company_forbidden", 403)
            require(row["state"]=="review" or change=="return" and row["state"]=="approved",
                    "company_editorial_state", 409)
            row["state"]="approved" if change=="approve" else "draft"
        else:
            raise MissionError("company_invalid", 400)
        row["updated_by"] = name
        row["updated_at"] = datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds")
        row["revision"] += 1
        return row, "editorial."+change

    def edit(self, account, name, cid, action, data, item_id=None):
        actor = self.identity(account)
        with self.transaction(True) as cur:
            doc = self.read(cur, cid, lock=True, actor=actor)
            member = doc["members"].get(actor)
            require(member, "company_not_found", 404)
            role = member["role"]
            result = {}
            if action == "development.update":
                require(role=="owner","company_forbidden",403)
                result["development"] = self.set_dev(doc,data)
            elif action == "work.update":
                result["record"], action = self.work_action(doc, member, data, item_id)
            elif action.startswith("editorial."):
                result["draft"], event = self.edit_editorial(doc, role, actor, name, data, item_id)
                if event is None:
                    return result
                action = event
            elif action == "plan.create":
                require(role in ADMIN, "company_forbidden", 403)
                ids, replay = self.add_plan(doc, actor, data)
                result["task_ids"] = ids
                if replay:
                    return result
            elif action.startswith("record."):
                require(role in EDIT, "company_forbidden", 403)
                result["record"] = self.record_view(self.record(doc, data, item_id, role, member["id"]), member)
            elif action.startswith("payment."):
                require(role in ADMIN, "company_forbidden", 403)
                result["payment"] = self.edit_payment(doc, action, data, item_id, name)
            elif action == "schedule.update":
                require(role in ADMIN, "company_forbidden", 403)
                require(any(info["id"] == item_id and info["role"] in EDIT for info in doc["members"].values()),
                        "company_member_not_found", 404)
                schedules = doc.setdefault("schedules", {})
                prior = schedules.get(item_id, {"revision":0,"days":None})
                require(type(data.get("revision")) is int and prior["revision"] == data["revision"], "company_conflict", 409)
                require("days" in data, "company_schedule_invalid")
                schedule = {"revision":prior["revision"]+1,"days":working_days(data["days"])}
                schedules[item_id] = schedule
                result["schedule"] = schedule
            elif action.startswith("client."):
                require(role in EDIT, "company_forbidden", 403)
                result["client"] = self.edit_client(doc, data, item_id, role)
            elif action.startswith("invite."):
                require(role in ADMIN, "company_forbidden", 403)
                if action == "invite.create":
                    require(not self.starter_active(doc) or len(doc["members"])<COMPANY_STARTER["seats"],
                            "company_starter_seats",409)
                    target = data.get("target")
                    require(isinstance(target,str) and ACCOUNT.fullmatch(target), "company_invite_invalid")
                    invited_role = choice(data.get("role"), ROLES-{"owner"} if role=="owner" else {"member","viewer"})
                    target_key = self.identity(target)
                    require(not any(m["invite_key"] == target_key for m in doc["members"].values()),
                            "company_already_member", 409)
                    for key, val in list(doc["invites"].items()):
                        if val["expires"] <= self.clock():
                            self.q(cur, "DELETE FROM velia_company_invites_v1 WHERE id=?", key)
                            del doc["invites"][key]
                        elif val["target"] == target:
                            require(role == "owner" or val["role"] in {"member","viewer"}, "company_forbidden", 403)
                            self.q(cur,"DELETE FROM velia_company_invites_v1 WHERE id=?",key)
                            del doc["invites"][key]
                    require(len(doc["invites"]) < MAX_INVITES, "company_limit", 409)
                    inv = {"target":target,"role":invited_role,"expires":int(self.clock())+INVITE_TTL}
                    iid = new_id()
                    doc["invites"][iid] = inv
                    self.q(cur, "INSERT INTO velia_company_invites_v1(id,company,target,expires) VALUES(?,?,?,?)",
                           iid, cid, target_key, inv["expires"])
                    result["invite"] = {"id":iid, **inv}
                else:
                    inv = doc["invites"].get(item_id)
                    require(inv, "company_invite_invalid", 404)
                    require(role == "owner" or inv["role"] in {"member","viewer"}, "company_forbidden", 403)
                    del doc["invites"][item_id]
                    self.q(cur, "DELETE FROM velia_company_invites_v1 WHERE id=?", item_id)
            else:
                require(role == "owner", "company_forbidden", 403)
                entry = next(((key,m) for key,m in doc["members"].items() if m["id"]==item_id), None)
                require(entry, "company_member_not_found", 404)
                key, target = entry
                require(target["role"] != "owner", "company_forbidden", 403)
                if action == "member.role":
                    target["role"] = choice(data.get("role"), ROLES-{"owner"})
                else:
                    del doc["members"][key]
                    doc.get("schedules",{}).pop(item_id,None)
                    self.q(cur, "DELETE FROM velia_company_members_v1 WHERE company=? AND actor=?", cid, key)
                    for rec in doc["records"].values():
                        if rec["assignee"] == item_id:
                            rec.pop("assignment_notice", None)
                            rec.pop("help", None)
                            rec.pop("work_reply", None)
                            if rec.get("workshop_track")=="sop":
                                rec["work_steps"]=[{"text":step["text"],"done":False} for step in rec.get("work_steps",[])]
                            else:
                                rec.pop("work_steps", None)
                            rec.pop("deadline_request", None)
                            rec.pop("deadline_result", None)
                            rec.pop("work_review", None)
                            rec.update(assignee=None, revision=rec["revision"]+1,
                                status="todo" if rec["kind"]=="booking" and rec["status"]=="doing" else rec["status"])
            self.audit(doc, name, action)
            self.save(cur, doc)
            return result


def setup_company(app, *, store, session_for, same_origin, json_response):
    async def lifecycle(_app):
        if store:
            # Optional module must not block boot of ordinary chat if its database is unavailable.
            try:
                await asyncio.to_thread(store.initialize)
                enabled[0] = True
            except Exception:
                LOG.error("VELIA_COMPANY_INIT_FAILED")
            if enabled[0]:
                try:
                    await asyncio.to_thread(store.initialize_starter)
                except Exception:
                    LOG.error("VELIA_COMPANY_STARTER_INIT_FAILED")
                try:
                    await asyncio.to_thread(store.initialize_chat)
                    chat_enabled[0] = True
                except Exception:
                    LOG.error("VELIA_COMPANY_CHAT_INIT_FAILED")
        yield
    enabled, chat_enabled = [False], [False]
    add_public_routes(app, store, enabled)
    dev_until = {}
    dev_slots = asyncio.Semaphore(3)
    work_slots = asyncio.Semaphore(6)
    work_until = {}
    app.cleanup_ctx.append(lifecycle)

    async def handle(request):
        def respond(value, status=200):
            response = json_response(value, status)
            response.headers["Cache-Control"] = "no-store"
            return response
        try:
            require(store and enabled[0], "company_unavailable", 503)
            require(request.method == "GET" or same_origin(request), "invalid_origin", 403)
            session = await session_for(request)
            require(session, "unauthorized", 401)
            account = store.account(session.user_id)
            name = str(getattr(session,"name","") or "Участник").strip()[:120] or "Участник"
            data = {}
            if request.method != "GET":
                data = await request.clone(client_max_size=24576).json()
                require(isinstance(data,dict) and data.get("account") == account, "company_account_changed", 403)
            route = request.match_info.route.name
            cid = request.match_info.get("cid")
            iid = request.match_info.get("iid")
            if route == "company.list":
                call, args = store.list, (account,)
            elif route == "company.create":
                call, args = store.create, (account,name,data)
            elif route == "company.accept":
                call, args = store.accept, (account,name,iid)
            elif route == "company.chat.list":
                require(chat_enabled[0], "company_chat_unavailable", 503)
                call, args = store.chat_list, (account,cid,request.query.get("before"),request.query.get("after"))
            elif route == "company.chat.send":
                require(chat_enabled[0], "company_chat_unavailable", 503)
                call, args = store.chat_send, (account,cid,data)
            elif route == "company.development.brief":
                tick = time.monotonic()
                if len(dev_until)>=2048:
                    for k,t in list(dev_until.items()):
                        if t<=tick:
                            del dev_until[k]
                require(dev_until.get(account,0)<=tick and len(dev_until)<2048 and not dev_slots.locked(),
                        "company_dev_rate",429)
                dev_until[account] = tick+25
                async with dev_slots:
                    result = await asyncio.to_thread(store.dev_brief,account,cid,data.get("project_id"))
                return respond({"ok":True,"account":account,**result})
            elif route.startswith("company.site-agent."):
                call, args = owner_action, (store,account,cid,iid,route.rsplit(".",1)[-1],data)
            elif route.startswith("company.work-agent."):
                action=route.rsplit(".",1)[-1]
                if action in {"run","model","dispatch-preview","propose"}:
                    tick=time.monotonic()
                    if len(work_until)>=4096:
                        for k,t in list(work_until.items()):
                            if t<=tick:
                                del work_until[k]
                    require(work_until.get(account,0)<=tick and len(work_until)<4096 and not work_slots.locked(),
                            "work_agent_busy",429)
                    work_until[account]=tick+1.5
                    async with work_slots:
                        if action=="model":
                            result=await work_agent_model(store,account,cid,iid,data)
                        elif action=="dispatch-preview":
                            result=await asyncio.to_thread(work_agent_dispatch_preview,store,account,cid,data)
                        elif action=="propose":
                            result=await asyncio.to_thread(work_agent_decisions,store,account,cid,iid,action,data,
                                                           working_bounds,unique_local_instant,utc_time)
                        else:
                            result=await asyncio.to_thread(work_agent_begin,store,account,cid,iid,data)
                    return respond({"ok":True,"account":account,**result})
                if action in {"workshop-preview","workshop-apply"}:
                    call,args=work_agent_workshop,(store,account,cid,action,data,utc_time,MAX_RECORDS)
                elif action in {"journal","propose","confirm","dismiss"}:
                    call,args=work_agent_decisions,(store,account,cid,iid,action,data,working_bounds,unique_local_instant,utc_time)
                else:
                    call,args=work_agent_catalog,(store,account,cid,iid,action,data)
            elif route == "company.booking":
                call, args = store.booking_preview, (account,cid,data)
            elif route == "company.editorial.list":
                call, args = store.editorial, (account,cid)
            elif route in {"company.view","company.brief"}:
                call, args = store.view, (account,cid,route=="company.brief")
            else:
                call, args = store.edit, (account,name,cid,route.removeprefix("company."),data,iid)
            result = await asyncio.to_thread(call,*args)
            return respond({"ok":True,"account":account,**result})
        except MissionError as exc:
            return respond({"ok":False,"error":exc.code},exc.status)
        except web.HTTPRequestEntityTooLarge:
            return respond({"ok":False,"error":"company_limit"},413)
        except (ValueError, TypeError):
            return respond({"ok":False,"error":"company_invalid"},400)
        except AuthenticationUnavailable:
            return respond({"ok":False,"error":"company_unavailable"},503)
        except Exception:
            LOG.error("VELIA_COMPANY_REQUEST_FAILED")
            return respond({"ok":False,"error":"company_unavailable"},503)

    prefix = "/web-api/v1/company"
    company = r"/companies/{cid:[a-f0-9]{32}}"
    item = r"/{iid:[a-f0-9]{32}}"
    for method,path,name in (
        ("GET","/companies","list"), ("POST","/companies","create"),
        ("GET",company,"view"), ("GET",company+"/brief","brief"),
        ("PATCH",company+"/development","development.update"), ("POST",company+"/development/brief","development.brief"),
        ("GET",company+"/chat","chat.list"), ("POST",company+"/chat","chat.send"),
        ("GET",company+"/site-agents","site-agent.list"),
        ("POST",company+"/site-agents","site-agent.create"),
        ("PATCH",company+"/site-agents"+item,"site-agent.update"),
        ("POST",company+"/site-agents"+item+"/preview","site-agent.preview"),
        ("POST",company+"/site-agents"+item+"/publish","site-agent.publish"),
        ("POST",company+"/site-agents"+item+"/pause","site-agent.pause"),
        ("POST",company+"/site-agents"+item+"/key","site-agent.key"),
        ("POST",company+"/site-agents"+item+"/revoke","site-agent.revoke"),
        ("GET",company+"/work-agents","work-agent.list"),
        ("POST",company+"/work-agents","work-agent.create"),
        ("POST",company+"/work-agents/dispatch-preview","work-agent.dispatch-preview"),
        ("POST",company+"/work-agents/workshop-preview","work-agent.workshop-preview"),
        ("POST",company+"/work-agents/workshop-apply","work-agent.workshop-apply"),
        ("PATCH",company+"/work-agents"+item,"work-agent.update"),
        ("POST",company+"/work-agents"+item+"/toggle","work-agent.toggle"),
        ("POST",company+"/work-agents"+item+"/run","work-agent.run"),
        ("POST",company+"/work-agents"+item+"/model","work-agent.model"),
        ("GET",company+"/work-agents"+item+"/journal","work-agent.journal"),
        ("POST",company+"/work-agents"+item+"/propose","work-agent.propose"),
        ("POST",company+"/work-agents"+item+"/confirm","work-agent.confirm"),
        ("POST",company+"/work-agents"+item+"/dismiss","work-agent.dismiss"),
        ("POST",company+"/booking-preview","booking"),
        ("POST",company+"/plans","plan.create"), ("POST",company+"/records","record.create"), ("PATCH",company+"/records"+item,"record.update"),
        ("POST",company+"/records"+item+"/work","work.update"),
        ("GET",company+"/editorial","editorial.list"), ("POST",company+"/editorial","editorial.create"), ("PATCH",company+"/editorial"+item,"editorial.update"),
        ("POST",company+"/clients","client.create"), ("PATCH",company+"/clients"+item,"client.update"),
        ("POST",company+"/invites","invite.create"), ("DELETE",company+"/invites"+item,"invite.revoke"),
        ("PATCH",company+"/members"+item,"member.role"), ("DELETE",company+"/members"+item,"member.remove"),
        ("PATCH",company+"/schedules"+item,"schedule.update"),
        ("PATCH",company+"/payments"+item,"payment.set"),
        ("POST",company+"/payments"+item+"/cost","payment.cost"),
        ("POST",company+"/payments"+item+"/receipts","payment.receipt"),
        ("POST",company+"/payments"+item+"/reversals","payment.reverse"),
        ("POST","/invites"+item+"/accept","accept"),
    ):
        app.router.add_route(method,prefix+path,handle,name="company."+name)
