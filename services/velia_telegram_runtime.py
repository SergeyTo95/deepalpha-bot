"""Opt-in bot inside the existing web process, with shared account/chat storage.

Updates are checkpointed before dispatch: a crash never replays a task or code.
An interrupted response remains in shared chat history; retry is user-initiated.
"""
import asyncio
from contextlib import suppress
import hashlib
import json
import logging
import os
import time
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit, urlunsplit

import aiohttp
from db.database import get_connection, ensure_user, is_user_banned
from services import velia_telegram_config as config
from services import velia_telegram_thoughts_bridge as notebook

logger = logging.getLogger(__name__)
MODES = {"/flash": "flash", "/quantum": "quantum", "/pro": "pro"}
NEW_CHAT = "velia:menu:new:v1"
WELCOME = "Привет! Я Велия. Напиши вопрос здесь или открой Велию: там история, проекты и инструменты."


def feature_url(base, section):
    if not base or section not in ("voice","tasks","connections"):
        return ""
    url = urlsplit(base)
    return urlunsplit((url.scheme,url.netloc,url.path or "/",urlencode({"velia_view":section}),""))


def valid_peer(user, chat):
    uid = user.get("id")
    return uid if type(uid) is int and uid>0 and not user.get("is_bot") and chat.get("type")=="private" and chat.get("id")==uid else None


class TelegramError(RuntimeError):
    def __init__(self, code=0, retry_after=5):
        super().__init__("telegram_request_failed")
        self.code = code
        self.retry_after = min(60, max(1, int(retry_after)))


def ensure_tables(conn):
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS velia_telegram_offsets (
            bot_id BIGINT PRIMARY KEY, next_update BIGINT NOT NULL DEFAULT 0)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS velia_telegram_chats (
            bot_id BIGINT NOT NULL, user_id BIGINT NOT NULL,
            conversation_id TEXT, mode TEXT NOT NULL DEFAULT 'flash'
            CHECK (mode IN ('flash','quantum','pro')), PRIMARY KEY(bot_id,user_id))""")
    conn.commit()


def offset(conn, bot_id, claim=None):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO velia_telegram_offsets(bot_id) VALUES (%s) ON CONFLICT DO NOTHING", (bot_id,))
        cur.execute("SELECT next_update FROM velia_telegram_offsets WHERE bot_id=%s FOR UPDATE", (bot_id,))
        current = int(cur.fetchone()[0])
        accepted = claim is not None and claim >= current
        if accepted:
            cur.execute("UPDATE velia_telegram_offsets SET next_update=%s WHERE bot_id=%s", (claim + 1, bot_id))
    conn.commit()
    return accepted if claim is not None else current


def conversation(bot_id, user_id, *, reset=False, mode=None):
    # The mapping transaction also serializes creation and checks ownership /
    # deleted history before reusing a conversation. No title-based matching.
    from services import velia_chat_service as chat
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO velia_telegram_chats(bot_id,user_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (bot_id, user_id))
            cur.execute("SELECT conversation_id,mode FROM velia_telegram_chats WHERE bot_id=%s AND user_id=%s FOR UPDATE", (bot_id, user_id))
            cid, current_mode = cur.fetchone()
            if reset or not cid or not chat.get_conversation(user_id, cid):
                cid = chat.create_conversation(user_id, "Telegram · VELIA")["id"]
            current_mode = mode or current_mode
            cur.execute("UPDATE velia_telegram_chats SET conversation_id=%s,mode=%s WHERE bot_id=%s AND user_id=%s", (cid, current_mode, bot_id, user_id))
        conn.commit()
        return cid, current_mode
    finally:
        conn.close()


class Runtime:
    def __init__(self, token, session):
        self._token, self.session = token, session
        self.bot_id = int(token.split(":")[0])
        self.tasks, self.active_users = set(), set()
        self.pairing = self.admin = None
        self.notebook_armed = {}

    async def api(self, method, **payload):
        if method not in {"getMe", "getWebhookInfo", "getUpdates", "sendMessage", "sendChatAction", "answerCallbackQuery"}:
            raise ValueError("telegram_method_not_allowed")
        try:
            async with self.session.post(f"https://api.telegram.org/bot{self._token}/{method}",
                    json=payload, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=40)) as response:
                chunks, size = [], 0
                async for chunk in response.content.iter_chunked(16384):
                    size += len(chunk)
                    if size > 1024 * 1024:
                        raise TelegramError()
                    chunks.append(chunk)
                data = json.loads(b"".join(chunks))
                if response.status != 200 or data.get("ok") is not True:
                    raise TelegramError(data.get("error_code", response.status),
                        (data.get("parameters") or {}).get("retry_after", 5))
                return data["result"]
        except TelegramError:
            raise
        except Exception:
            # Request exception messages can contain the bot-token URL.
            raise TelegramError() from None

    async def verify(self):
        identity = await self.api("getMe")
        name = config.configured_username()
        if identity.get("is_bot") is not True or identity.get("id") != self.bot_id or str(identity.get("username", "")).lower() != name.lower():
            raise ValueError("velia_bot_identity_mismatch")
        webhook = await self.api("getWebhookInfo")
        if webhook.get("url"):
            raise ValueError("velia_bot_webhook_already_configured")
        return identity["username"]

    async def send(self, user_id, text, **kwargs):
        # Plain text for model replies; HTML is used only by trusted code templates.
        await self.api("sendMessage", chat_id=user_id, text=text,
            disable_web_page_preview=True, **kwargs)

    def buttons(self, uid=None):
        base = config.web_url()
        main = [{"text":"➕ Новый чат","callback_data":NEW_CHAT}]
        if notebook.secret_for(uid):
            main.insert(0,{"text":notebook.BUTTON,"callback_data":notebook.CALLBACK})
        elif base:
            main.insert(0,{"text":"🎙 Голос в Велии","url":feature_url(base,"voice")})
        rows = [main]
        if base:
            rows.insert(0,[{"text":"Открыть VELIA","url":base}])
            rows.append([{"text":"Задачи и напоминания","url":feature_url(base,"tasks")},
                         {"text":"Подключения","url":feature_url(base,"connections")}])
        rows.append([{"text":"Получить код входа","url":f"https://t.me/{config.configured_username()}?start=velia_connect"}])
        return {"inline_keyboard":rows}

    async def notebook_event(self, uid, raw, update_id, command=None):
        secret = notebook.secret_for(uid)
        if not secret or type(update_id) is not int:
            return False
        # Only a specific action or the first eligible audio after that action leaves this bot.
        if command:
            event = notebook.compact(uid,"command",update_id,int(time.time()),text=command)
            if command=="/notebook_off":
                self.notebook_armed.pop(uid,None)
        else:
            if self.notebook_armed.get(uid,0)<=time.monotonic():
                self.notebook_armed.pop(uid,None)
                return False
            meta = dict(raw)
            if isinstance(meta.get("voice"),dict):
                meta["voice"] = SimpleNamespace(**meta["voice"])
            event = notebook.relay_message(SimpleNamespace(**meta),uid)
            if not event:
                return False
        outcome = await notebook.forward(event,secret)
        if outcome=="armed":
            self.notebook_armed[uid]=time.monotonic()+300
        elif not command and outcome in ("accepted","duplicate","limited","not_armed"):
            self.notebook_armed.pop(uid,None)
        if outcome not in ("accepted","duplicate","armed"):
            await self.send(uid,"Лимит записей на сегодня исчерпан." if outcome=="limited" else
                    "Голосовой блокнот пока недоступен. Можно продолжить текстом.",reply_markup=self.buttons(uid))
        return True

    async def handle_callback(self, update):
        cb = update.get("callback_query") or {}
        raw = cb.get("message") or {}
        author, user, chat = raw.get("from") or {}, cb.get("from") or {}, raw.get("chat") or {}
        uid=valid_peer(user,chat)
        action, identity=cb.get("data"),cb.get("id")
        if (not uid or type(update.get("update_id")) is not int or author.get("id")!=self.bot_id
                or author.get("is_bot") is not True or action not in (NEW_CHAT,notebook.CALLBACK)
                or not isinstance(identity,str) or not 1<=len(identity)<=64):
            return
        # ACK only Telegram's callback; existing login and model controls are unchanged.
        with suppress(TelegramError):
            await self.api("answerCallbackQuery",callback_query_id=identity)
        if await asyncio.to_thread(is_user_banned,uid):
            await self.send(uid,"Доступ к аккаунту ограничен.")
            return
        if action==notebook.CALLBACK:
            if not await self.notebook_event(uid,{},update["update_id"],"/notebook"):
                await self.send(uid,"Блокнот пока недоступен.",reply_markup=self.buttons(uid))
            return
        await self.dispatch_chat(uid,user,"/new","/new",update["update_id"])

    async def handle(self, update):
        if "callback_query" in update:
            return await self.handle_callback(update)
        raw=update.get("message") or {}
        user, chat = raw.get("from") or {}, raw.get("chat") or {}
        uid=valid_peer(user,chat)
        stamp=raw.get("date")
        if not uid or type(stamp) is not int or not -30 <= time.time()-stamp<=300:
            return
        if await asyncio.to_thread(is_user_banned,uid):
            await self.send(uid,"Доступ к аккаунту ограничен.")
            return
        text=str(raw.get("text") or "").strip()
        command=text.split(maxsplit=1)[0].split("@")[0].lower() if text else ""
        if command=="/login":
            text="/start velia_connect"
        # Notebook pairing codes are a distinct namespace; never fall into login handling.
        match=notebook.PAIR.fullmatch(text)
        if match and await self.notebook_event(uid,raw,update["update_id"],"/start note_"+match[1]):
            return
        if command in ("/notebook","/notebook_off") and await self.notebook_event(uid,raw,update["update_id"],command):
            return
        if raw.get("voice") and await self.notebook_event(uid,raw,update["update_id"]):
            return
        if text in {"/start velia_connect", "/start velia_admin_login"} or command == "/start" and len(text.split()) == 2:
            from aiogram.dispatcher.handler import CancelHandler
            from services.velia_telegram_pairing_service import VeliaTelegramPairingMiddleware
            from services.velia_admin_telegram_auth_service import VeliaAdminTelegramAuthMiddleware
            if self.pairing is None:
                self.pairing,self.admin=VeliaTelegramPairingMiddleware(),VeliaAdminTelegramAuthMiddleware()
            message=SimpleNamespace(text=text,from_user=SimpleNamespace(id=uid,username=user.get("username",""),
                 first_name=user.get("first_name","")),chat=SimpleNamespace(type="private"),
                 answer=lambda value,**kw:self.send(uid,value,**{k:v for k,v in kw.items() if k!="disable_web_page_preview"}))
            try:
                await self.admin.on_pre_process_message(message,{})
                await self.pairing.on_pre_process_message(message,{})
            except CancelHandler:
                return
        if command in {"/start","/help"}:
            await self.send(uid,WELCOME,reply_markup=self.buttons(uid))
            return
        await self.dispatch_chat(uid,user,text,command,update["update_id"])

    async def dispatch_chat(self,uid,user,text,command,update_id):
        from services import velia_chat_service as service
        if not service.is_velia_chat_enabled_for_user(uid):
            await self.send(uid,"Общение с Велией пока недоступно для этого аккаунта.")
            return
        if uid in self.active_users:
            await self.send(uid,"Я ещё готовлю ответ. Дождись завершения, затем продолжим.")
            return
        if not text or command.startswith("/") and command not in {*MODES,"/new"}:
            await self.send(uid,"Здесь можно написать сообщение. Голос и файлы доступны в Велии.",reply_markup=self.buttons(uid))
            return
        if len(text)>12000 or len(self.tasks)>=2:
            await self.send(uid,"Сократи сообщение или попробуй немного позже — сейчас я занята.")
            return
        self.active_users.add(uid)
        task=asyncio.create_task(self.reply(uid,user,text,command,update_id))
        self.tasks.add(task)
        task.add_done_callback(lambda done:(self.tasks.discard(done),self.active_users.discard(uid)))

    async def reply(self, uid, user, text, command, update_id):
        try:
            await asyncio.to_thread(ensure_user, uid, username=str(user.get("username") or ""),
                first_name=str(user.get("first_name") or ""), source="velia_telegram")
            cid, mode = await asyncio.to_thread(conversation, self.bot_id, uid,
                reset=command == "/new", mode=MODES.get(command))
            if command in MODES or command == "/new":
                await self.send(uid, "Новый чат открыт. Что обсудим?" if command=="/new" else f"Готова. Режим VELIA {mode.upper()}. Можем продолжать.")
                return
            with suppress(TelegramError):
                await self.api("sendChatAction", chat_id=uid, action="typing")
            from services import velia_chat_service as service
            result = await asyncio.to_thread(service.send_message, uid, cid, text,
                idempotency_key=f"tg:{self.bot_id}:{update_id}", chat_mode=mode)
            answer = (result.get("assistant_message") or {}).get("content")
            if not result.get("ok") or not answer:
                code = str(result.get("error") or "")
                message = "Для PRO нужны токены на балансе." if code in {"pro_tokens_required", "insufficient_tokens"} else "Не удалось получить ответ. Попробуй позже или открой этот диалог в VELIA."
                await self.send(uid, message, reply_markup=self.buttons(uid))
                return
            # UTF-16 length stays below Telegram's limit, including emoji.
            for start in range(0, len(answer), 1900):
                await self.send(uid, answer[start:start + 1900])
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("VELIA_TELEGRAM_REPLY_INTERRUPTED")

    async def run(self):
        from services import velia_chat_service as service
        name = await self.verify()
        # Runtime is installed after the complete shared chat pipeline.
        if not callable(getattr(service, "send_message", None)):
            raise ValueError("velia_chat_not_ready")
        conn = None
        key = int.from_bytes(hashlib.sha256(f"velia:telegram:{self.bot_id}".encode()).digest()[:8], "big", signed=True)
        try:
            conn = await asyncio.to_thread(get_connection)
            def initialize():
                ensure_tables(conn)
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_try_advisory_lock(%s)", (key,))
                    locked = cur.fetchone()[0]
                conn.commit()
                return locked
            if not await asyncio.to_thread(initialize):
                return
            config.mark_verified(name)
            logger.info("VELIA_TELEGRAM_READY username=%s", name)
            while True:
                next_update = await asyncio.to_thread(offset, conn, self.bot_id)
                try:
                    updates = await self.api("getUpdates", offset=next_update, timeout=25, limit=10, allowed_updates=["message","callback_query"])
                except TelegramError as exc:
                    if exc.code in {401, 403, 409}:
                        raise
                    await asyncio.sleep(exc.retry_after)
                    continue
                for update in updates:
                    update_id = update.get("update_id")
                    if not isinstance(update_id, int) or not await asyncio.to_thread(offset, conn, self.bot_id, update_id):
                        continue
                    try:
                        await self.handle(update)
                    except Exception:
                        logger.warning("VELIA_TELEGRAM_UPDATE_INTERRUPTED")
        finally:
            config.mark_verified()
            for task in list(self.tasks):
                task.cancel()
            if self.tasks:
                await asyncio.gather(*self.tasks, return_exceptions=True)
            if conn is not None:
                conn.close()


async def lifecycle(app):
    async def supervise():
        while True:
            try:
                token = config.dedicated_token()
                async with aiohttp.ClientSession(trust_env=False) as session:
                    await Runtime(token, session).run()
            except asyncio.CancelledError:
                raise
            except ValueError:
                logger.warning("VELIA_TELEGRAM_CONFIGURATION_REJECTED")
                return
            except TelegramError as exc:
                logger.warning("VELIA_TELEGRAM_API_UNAVAILABLE status=%s", exc.code)
                if exc.code in {401, 403, 409}:
                    return
                await asyncio.sleep(exc.retry_after)
            except Exception:
                logger.warning("VELIA_TELEGRAM_STORAGE_UNAVAILABLE")
            await asyncio.sleep(5)
    task = None
    environment = os.getenv("RAILWAY_ENVIRONMENT_NAME", "production").lower()
    if config.enabled() and environment in {"production", "prod"}:
        task = asyncio.create_task(supervise())
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

