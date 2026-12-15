"""Opt-in inbound-only WhatsApp Cloud API channels. No web/agent tools, blasts or templates."""
import asyncio
from contextlib import closing, suppress
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
from threading import Lock
import time
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar, web

MAX_BODY = 128 * 1024
QUEUE_LIMIT = 24
FRESH = 600
PHONE = re.compile(r"[1-9][0-9]{7,14}\Z")
META_ID = re.compile(r"[0-9]{5,32}\Z")
WAMID = re.compile(r"wamid\.[A-Za-z0-9_+./=-]{4,244}\Z")
VERSION = re.compile(r"v[0-9]{1,3}\.[0-9]{1,2}\Z")
# Calling codes only, never inferred from prose, IP, browser language, or BSUID.
EEA = frozenset("30 31 32 33 34 36 39 40 43 45 46 47 48 49 351 352 353 354 356 357 358 359 370 371 372 385 386 420 421 423".split())
START = frozenset({"start", "/start", "начать", "başla", "basla"})
STOP = frozenset({"stop", "/stop", "стоп", "dur", "durdur"})
SENSITIVE = re.compile(
    r"(?<!\d)(?:\d[ \u00a0-]?){12,18}\d(?!\d)|"
    r"(?:\bcvv2?\b|\bcvc2?\b|\botp\b|код подтверждения|one[- ]time code|doğrulama kodu)\s*[:=\-]?\s*\d{3,10}",
    re.IGNORECASE,
)


def market(number):
    if not isinstance(number, str) or not PHONE.fullmatch(number):
        return None
    if number.startswith("90") and len(number) == 12:
        return "TR"
    if number.startswith("55") and len(number) in (12, 13):
        return "BR"
    if number.startswith("3906698"):
        return None  # Conservative exclusion for Vatican geographic numbering.
    if any(number.startswith(code) for code in EEA):
        return "EEA"
    return None


@dataclass(frozen=True)
class Channel:
    waba: str
    phone: str
    kind: str


@dataclass(frozen=True)
class Config:
    app_secret: str
    verify_token: str
    access_token: str
    graph_version: str
    channels: tuple
    ai_markets: frozenset
    pilots: frozenset
    human_url: str
    privacy_url: str
    origin: str


@dataclass(frozen=True)
class Incoming:
    channel: Channel
    sender: str
    ident: str
    timestamp: int
    text: str


def read_config(origin, values=None, allow_ai=False):
    env = os.environ if values is None else values
    get = lambda name: str(env.get("VELIA_WA_" + name, "") or "").strip()
    secret, verify, token, version = [get(key) for key in ("APP_SECRET", "VERIFY_TOKEN", "ACCESS_TOKEN", "GRAPH_VERSION")]
    if not VERSION.fullmatch(version) or any(
        len(value) < 16 or any(c.isspace() for c in value) or "${{" in value for value in (secret, verify, token)
    ):
        return None
    human = get("HUMAN_SUPPORT_URL")
    def own_https(value):
        try:
            dest, source = urlsplit(value), urlsplit(origin)
            return (dest.scheme == "https" and dest.netloc == source.netloc and dest.path not in ("", "/")
                    and not any(c.isspace() for c in value) and not dest.query and not dest.fragment)
        except ValueError:
            return False
    if not own_https(human):
        human = ""
    privacy = get("AI_PRIVACY_URL")
    if not own_https(privacy):
        privacy = ""
    channels = []
    def add(kind):
        waba, phone = get(kind.upper() + "_WABA_ID"), get(kind.upper() + "_PHONE_ID")
        if META_ID.fullmatch(waba) and META_ID.fullmatch(phone):
            channels.append(Channel(waba, phone, kind))
    if human and get("SUPPORT_ENABLED").lower() == "true":
        add("support")
    markets = frozenset(get("AI_MARKETS").upper().replace(",", " ").split())
    pilots = frozenset(word.removeprefix("+") for word in get("AI_PILOT_NUMBERS").replace(",", " ").split())
    if (allow_ai and privacy and get("AI_ONBOARDING_VERIFIED").lower() == "true" and markets
            and markets <= {"EEA", "BR", "TR"} and 0 < len(pilots) <= 30
            and all(market(phone) in markets for phone in pilots)):
        add("ai")
    configured_ai_phone = get("AI_PHONE_ID")
    if not channels or len({channel.phone for channel in channels}) != len(channels):
        return None
    if configured_ai_phone and any(c.kind == "support" and c.phone == configured_ai_phone for c in channels):
        return None
    return Config(secret, verify, token, version, tuple(channels), markets, pilots, human, privacy, origin)


def signed(body, header, app_secret):
    if not isinstance(header, str) or not re.fullmatch(r"sha256=[a-f0-9]{64}", header):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


def items(value):
    return value if isinstance(value, list) else []


def record(value):
    return value if isinstance(value, dict) else {}


def inbound(value, config, now):
    if record(value).get("object") != "whatsapp_business_account":
        return []
    routes = {(channel.waba, channel.phone): channel for channel in config.channels}
    received = []
    for entry in map(record, items(value.get("entry"))):
        waba = entry.get("id")
        if not isinstance(waba, str):
            continue
        for change in map(record, items(entry.get("changes"))):
            payload = record(change.get("value"))
            if change.get("field") != "messages" or payload.get("messaging_product") != "whatsapp":
                continue
            phone = record(payload.get("metadata")).get("phone_number_id")
            channel = routes.get((waba, phone)) if isinstance(phone, str) else None
            if not channel:
                continue
            for msg in map(record, items(payload.get("messages"))):
                group_keys = {"group", "group_id", "group_info", "group_invite", "group_jid"}
                if any(group_keys & value.keys() for value in (payload, msg, record(msg.get("context")))):
                    continue
                if msg.get("recipient_type", "individual") != "individual":
                    continue
                sender, ident, timestamp = msg.get("from"), msg.get("id"), msg.get("timestamp")
                text = record(msg.get("text")).get("body")
                if (msg.get("type") != "text" or not isinstance(sender, str) or not PHONE.fullmatch(sender)
                        or not isinstance(ident, str) or not WAMID.fullmatch(ident)
                        or not isinstance(timestamp, str) or not re.fullmatch(r"[0-9]{9,12}", timestamp)
                        or not isinstance(text, str) or not text.strip() or len(text) > 1800):
                    continue
                sent = int(timestamp)
                if not now - FRESH <= sent <= now + 60:
                    continue
                if channel.kind == "ai" and (sender not in config.pilots or market(sender) not in config.ai_markets):
                    continue
                received.append(Incoming(channel, sender, ident, sent, text.strip()))
                if len(received) > QUEUE_LIMIT:
                    return received
    return received


class State:
    """Durable, keyed digests only. Message content and phone numbers never go into SQL."""
    def __init__(self, workspace):
        self.db = workspace
        self._lock = Lock()
        self._ready = False

    def _init(self):
        if self._ready:
            return
        with self._lock:
            if self._ready:
                return
            with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
                cur.execute("CREATE TABLE IF NOT EXISTS velia_wa_events (event_key TEXT PRIMARY KEY, day BIGINT NOT NULL)")
                cur.execute("CREATE TABLE IF NOT EXISTS velia_wa_budget (budget_key TEXT NOT NULL, day BIGINT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (budget_key, day))")
                cur.execute("CREATE TABLE IF NOT EXISTS velia_wa_opt (owner_key TEXT PRIMARY KEY, allowed INTEGER NOT NULL, changed BIGINT NOT NULL)")
                conn.commit()
            self._ready = True

    def key(self, *parts):
        return hmac.new(self.db.secret, ("velia-whatsapp-v1:" + ":".join(parts)).encode(), hashlib.sha256).hexdigest()

    def reserve(self, event, now):
        self._init()
        sql = self.db.execute
        day = int(now) // 86400
        event_key = self.key("event", event.channel.phone, event.ident)
        kind = event.channel.kind
        limits = ((self.key("all", kind), 80 if kind == "ai" else 250),
                  (self.key("sender", event.channel.phone, event.sender), 8 if kind == "ai" else 12))
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            sql(cur, "DELETE FROM velia_wa_events WHERE day<?", (day - 1,))
            sql(cur, "DELETE FROM velia_wa_budget WHERE day<?", (day - 1,))
            sql(cur, "INSERT INTO velia_wa_events (event_key,day) VALUES (?,?) ON CONFLICT(event_key) DO NOTHING", (event_key, day))
            if cur.rowcount != 1:
                conn.rollback()
                return False
            for key, limit in limits:
                sql(cur, "INSERT INTO velia_wa_budget (budget_key,day,n) VALUES (?,?,1) "
                    "ON CONFLICT(budget_key,day) DO UPDATE SET n=velia_wa_budget.n+1 WHERE velia_wa_budget.n<?", (key, day, limit))
                if cur.rowcount != 1:
                    conn.rollback()
                    return False
            conn.commit()
            return True

    def consent(self, event, state=None):
        self._init()
        key = self.key("opt", event.channel.phone, event.sender)
        sql = self.db.execute
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if state is not None:
                sql(cur, "INSERT INTO velia_wa_opt (owner_key,allowed,changed) VALUES (?,?,?) "
                    "ON CONFLICT(owner_key) DO UPDATE SET allowed=excluded.allowed,changed=excluded.changed "
                    "WHERE excluded.changed>velia_wa_opt.changed OR "
                    "(excluded.changed=velia_wa_opt.changed AND "
                    "(excluded.allowed=0 OR velia_wa_opt.allowed=2 AND excluded.allowed=1))",
                    (key, state, event.timestamp))
                if cur.rowcount != 1:
                    conn.rollback()
                    return None
                conn.commit()
                return state
            sql(cur, "SELECT allowed FROM velia_wa_opt WHERE owner_key=?", (key,))
            row = cur.fetchone()
            return row[0] if row else None


def language(event):
    if re.search(r"[А-Яа-яЁё]", event.text):
        return "ru"
    if market(event.sender) == "TR" or re.search(r"[çğıöşüİÇĞÖŞÜ]", event.text):
        return "tr"
    if market(event.sender) == "BR" or event.sender.startswith("351"):
        return "pt"
    return "en"


def support_reply(event, config):
    text = event.text.strip().casefold()
    lane = (
        "login" if text in {"1", "вход", "не могу войти", "login", "giriş", "acesso", "entrar"} else
        "billing" if text in {"2", "подписка", "оплата", "billing", "subscription", "abonelik", "assinatura"} else
        "issue" if text in {"3", "ошибка", "не работает", "error", "hata", "erro"} else "menu"
    )
    strings = {
        "ru": {
            "login": "Открой Velia и войди тем же способом, что и раньше. Не присылай пароль или код.",
            "billing": "Проверь подписку в аккаунте Velia. Здесь мы не проверяем списания и не принимаем реквизиты.",
            "issue": "Передай сотруднику название экрана и текст ошибки без личных данных.",
            "menu": "Поддержка Velia. Напиши 1 — вход, 2 — подписка, 3 — ошибка. Команда STOP выключает ответы.",
            "human": "Связаться с сотрудником: ",
        },
        "tr": {
            "login": "Velia’yı aç ve daha önce kullandığın yöntemle giriş yap. Şifre veya kod gönderme.",
            "billing": "Aboneliğini Velia hesabında kontrol et. Burada ödeme bilgisi almıyoruz.",
            "issue": "Kişisel bilgi paylaşmadan ekran adını ve hata mesajını destek ekibine ilet.",
            "menu": "Velia Destek: 1 giriş, 2 abonelik, 3 hata. Yanıtları kapatmak için STOP yaz.",
            "human": "Destek ekibi: ",
        },
        "pt": {
            "login": "Abra a Velia e use seu método habitual de login. Não envie senhas ou códigos.",
            "billing": "Consulte a assinatura na sua conta Velia. Não envie dados de pagamento aqui.",
            "issue": "Informe à equipe qual tela falhou e qual erro apareceu, sem dados pessoais.",
            "menu": "Suporte Velia: 1 acesso, 2 assinatura, 3 erro. Envie STOP para desativar respostas.",
            "human": "Falar com a equipe: ",
        },
        "en": {
            "login": "Open Velia and use your usual sign-in method. Do not send passwords or codes.",
            "billing": "Check subscriptions in your Velia account. Do not share payment details here.",
            "issue": "Tell support the screen name and error, without personal information.",
            "menu": "Velia Support: reply 1 for sign-in, 2 for subscriptions, 3 for errors. Send STOP to stop replies.",
            "human": "Contact a human: ",
        },
    }[language(event)]
    return strings[lane] + "\n" + strings["human"] + config.human_url


def ai_notice(event, config):
    text = {
        "ru": "Это ИИ-помощник Velia. Для ответа текст передаётся модели. Не отправляй личные данные и коды. Чтобы согласиться, напиши START. Чтобы остановить ответы, напиши STOP.",
        "tr": "Bu, Velia yapay zekâ asistanı. Yanıt için mesajın modele iletilir. Kişisel bilgi veya kod gönderme. Onay için START, yanıtları durdurmak için STOP yaz.",
        "pt": "Este é o assistente de IA da Velia. O texto é enviado ao modelo para responder. Não envie dados pessoais ou códigos. Responda START para aceitar ou STOP para parar.",
        "en": "This is Velia, an AI assistant. We send your text to a model to answer. Don’t share personal data or codes. Reply START to opt in, or STOP to opt out.",
    }[language(event)]
    return text + "\n" + config.privacy_url


async def handle(event, config, store, send, generate, now=time.time):
    if (event.channel not in config.channels or not now()-FRESH <= event.timestamp <= now()+60
            or (event.channel.kind == "ai" and (not callable(generate) or event.sender not in config.pilots
                                               or market(event.sender) not in config.ai_markets))):
        return
    command = event.text.casefold()
    if command in STOP:
        # A revocation is never blocked by a reply quota. Stale events cannot override newer consent.
        await asyncio.to_thread(store.consent, event, 0)
        return
    if not await asyncio.to_thread(store.reserve, event, now()):
        return
    opted = await asyncio.to_thread(store.consent, event)
    disclose = False
    if event.channel.kind == "support":
        if command in START:
            if await asyncio.to_thread(store.consent, event, 1) != 1:
                return
        elif opted == 0:
            return
        reply = support_reply(event, config)
    elif command in START:
        if opted not in (1, 2):
            disclose = True
            reply = ai_notice(event, config)
        else:
            if await asyncio.to_thread(store.consent, event, 1) != 1:
                return
            reply = {"ru": "Готово. Напиши вопрос.", "tr": "Hazır. Sorunu yaz.", "pt": "Pronto. Envie sua pergunta.", "en": "Ready. Send a question."}[language(event)]
    elif opted != 1:
        if opted in (0, 2):
            return
        disclose = True
        reply = ai_notice(event, config)
    elif SENSITIVE.search(event.text):
        reply = {"ru": "Убери реквизиты и коды и повтори вопрос.",
                 "tr": "Ödeme bilgilerini veya kodları kaldırıp tekrar yaz.", "pt": "Retire dados de pagamento ou códigos e tente novamente.",
                 "en": "Remove payment details or codes and try again."}[language(event)]
    else:
        messages = [
            {"role": "system", "content": "You are Velia, a text-only AI assistant. Answer briefly in the user's language. You cannot send messages to other people, take actions, browse, access accounts, or see chat history. Never request passwords, payment credentials, or codes."},
            {"role": "user", "content": event.text},
        ]
        try:
            async with asyncio.timeout(22):
                result = await generate("velia-flash", messages, max_tokens=240)
            reply = result.strip() if isinstance(result, str) else ""
        except Exception:
            reply = ""
        if not reply:
            reply = {"ru": "Не удалось ответить. Попробуй позже.", "tr": "Yanıt veremedim. Daha sonra tekrar dene.",
                     "pt": "Não consegui responder. Tente novamente mais tarde.", "en": "I couldn’t answer. Please try again later."}[language(event)]
        if await asyncio.to_thread(store.consent, event) != 1:
            return
    if now() - event.timestamp <= FRESH:
        await send(event, reply[:1800])
        if disclose:
            # An unsuccessful delivery cannot authorize the following START.
            await asyncio.to_thread(store.consent, event, 2)


def setup_whatsapp(app, *, origin, workspace, generate=None, config=None, sender=None, clock=time.time):
    config = config or read_config(origin, allow_ai=callable(generate))
    if not workspace or not config:
        return
    queue = asyncio.Queue(QUEUE_LIMIT)
    store = State(workspace)

    async def verify(request):
        challenge = request.query.get("hub.challenge", "")
        supplied = request.query.get("hub.verify_token", "")
        if (request.query.get("hub.mode") != "subscribe" or not re.fullmatch(r"[0-9]{1,32}", challenge)
                or not hmac.compare_digest(config.verify_token.encode(), supplied.encode())):
            return web.Response(status=403)
        return web.Response(text=challenge, headers={"Cache-Control": "no-store"})

    async def receive(request):
        if request.content_type != "application/json" or (request.content_length or 0) > MAX_BODY:
            return web.Response(status=413)
        body = bytearray()
        async for chunk in request.content.iter_chunked(8192):
            body.extend(chunk)
            if len(body) > MAX_BODY:
                return web.Response(status=413)
        if not signed(body, request.headers.get("X-Hub-Signature-256"), config.app_secret):
            return web.Response(status=403)
        try:
            messages = inbound(json.loads(body), config, clock())
        except (ValueError, UnicodeError, RecursionError):
            return web.Response(status=400)
        if len(messages) + queue.qsize() > QUEUE_LIMIT:
            return web.Response(status=503)
        for event in messages:
            queue.put_nowait(event)
        return web.Response(status=200)

    async def lifecycle(_app):
        async with ClientSession(timeout=ClientTimeout(total=8), cookie_jar=DummyCookieJar(), trust_env=False) as client:
            async def send(event, text):
                payload = {"messaging_product": "whatsapp", "recipient_type": "individual",
                           "to": event.sender, "type": "text", "text": {"body": text, "preview_url": False}}
                url = "https://graph.facebook.com/" + config.graph_version + "/" + event.channel.phone + "/messages"
                async with client.post(url, json=payload, headers={"Authorization": "Bearer " + config.access_token},
                                       allow_redirects=False) as response:
                    if response.status // 100 != 2:
                        raise RuntimeError("whatsapp_send_unconfirmed")

            async def consume():
                while True:
                    event = await queue.get()
                    try:
                        if clock() - event.timestamp <= FRESH:
                            await handle(event, config, store, sender or send, generate, clock)
                    except Exception:
                        # Do not log the signed request, message, sender, model error or credential.
                        pass
                    finally:
                        queue.task_done()

            # One worker: per-sender opt-in/out transitions retain arrival order.
            task = asyncio.create_task(consume())
            try:
                yield
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app.cleanup_ctx.append(lifecycle)
    app.router.add_get("/integrations/whatsapp/webhook", verify)
    app.router.add_post("/integrations/whatsapp/webhook", receive)
