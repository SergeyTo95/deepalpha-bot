"""Local model egress minimisation. No new service, AI model or content store.
Pattern matching is not an anonymisation guarantee. Credentials are irreversibly
removed from outgoing payloads; identity maps live only in the current request.
"""
import json
import logging
import os
import re
import secrets
from contextvars import ContextVar
from functools import lru_cache, wraps
from urllib.parse import urlsplit

LOG = logging.getLogger(__name__)
_SCOPE = ContextVar("velia_privacy_scope", default=None)
_REMOVED = "[VELIA_SECRET_REMOVED]"
_PREFIX = "[[VP_"
_MARKER = re.compile(r"\[\[VP_[0-9a-f]{16}_[1-9][0-9]{0,3}\]\]")
_PEM = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)")
_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])(?:sk-(?:proj-|ant-api\d+-)?[A-Za-z0-9_-]{12,}|"
    r"gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"ya29\.[A-Za-z0-9_.-]{12,}|1//[A-Za-z0-9_-]{12,}|"
    r"xox[baprs]-[A-Za-z0-9-]{12,}|(?:AKIA|ASIA)[A-Z0-9]{16}|"
    r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})")
_BEARER = re.compile(r"(?i)\b(Bearer|Basic)[ \t]+[A-Za-z0-9+/_=.-]{12,}")
_SECRET_LABEL = re.compile(
    r"""(?im)(?P<label>(?<![\w])(?:[\w.-]{0,64}?(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|client[_ -]?secret|private[_ -]?key|secret[_ -]?key|password|passwd|пароль|апи[_ -]?ключ|api[_ -]?ключ|токен доступа|секретный ключ))["']?[ \t]*[:=][ \t]*)(?P<value>"[^"\r\n]{1,2048}"|'[^'\r\n]{1,2048}'|[^\r\n,;]{1,2048})""")
_URL_CREDENTIAL = re.compile(r"(?i)\b((?:https?|postgres(?:ql)?|redis|mysql)://)[^/\s@]+:[^/\s@]+@")
_URL_SECRET = re.compile(r"(?i)([?&](?:api[_-]?key|key|token|access_token|refresh_token|client_secret|password|signature)=)[^&\s#]+")
_EMAIL = re.compile(r"(?i)(?<![\w.+-])[A-Z0-9.!#$%&'*+/=?^_{}|~-]{1,64}@[A-Z0-9-]{1,63}(?:\.[A-Z0-9-]{1,63})+")
_PHONE = re.compile(r"(?<![\w\d])\+\d(?:[ \t().-]?\d){7,14}(?!\d)")
_CARD = re.compile(r"(?<![\w\d])(?:\d[ -]?){12,18}\d(?![\w\d])")
_ID_LABEL = re.compile(
    r"(?im)(?P<label>^[ \t]*(?:full name|patient name|legal name|фио|ф\.и\.о\.|имя пациента|полное имя|адрес проживания|домашний адрес|home address|residential address|passport(?: number)?|паспорт(?: номер)?|номер паспорта|national id|personal id|инн|снилс|phone(?: number)?|телефон)[ \t]*[:=][ \t]*)(?P<value>[^\r\n]{2,240})")
_SECRET_FIELD = re.compile(r"(?i)(?:^|[_-])(?:password|passwd|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|private[_-]?key|secret)(?:$|[_-])")
_PRIVATE_FIELD = re.compile(r"(?i)^(?:email|e_mail|phone|phone_number|full_name|patient_name|legal_name|home_address|residential_address|passport_number|national_id)$")
_BINARY_TYPES = {"image_url", "input_image", "input_audio", "audio", "file", "input_file", "video_url"}


class PrivacyBlocked(ValueError):
    def __init__(self, code="privacy_input_blocked"):
        self.code = code
        super().__init__(code)


def enabled():
    return os.getenv("VELIA_PRIVACY_SHIELD_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def applies(feature=""):
    return enabled() and (_SCOPE.get() is not None or str(feature).lower().startswith("velia"))


@lru_cache(maxsize=1)
def _configured_secrets():
    # Only process configuration, never DB records or arbitrary user data.
    # Railway environment changes restart the process and therefore this cache.
    values = set()
    for name, value in os.environ.items():
        if (name.endswith(("_API_KEY", "_TOKEN", "_SECRET", "_PASSWORD", "_FERNET_KEY"))
                or name in {"DATABASE_URL", "REDIS_URL", "MASTER_ENCRYPTION_KEY", "VELIA_STORAGE_ROOT_KEY", "VELIA_STORAGE_PREVIOUS_ROOT_KEY", "VELIA_R2_SECRET_ACCESS_KEY", "VELIA_R2_ACCESS_KEY_ID"}):
            if 16 <= len(value) <= 4096 and not value.startswith("${{"):
                values.add(value)
    return tuple(sorted(values, key=lambda value: (-len(value), value)))[:256]


def _luhn(value):
    digits = [int(c) for c in value if "0" <= c <= "9"]
    if not 13 <= len(digits) <= 19 or len(set(digits)) == 1:
        return False
    total = 0
    for i, n in enumerate(reversed(digits)):
        n = n * 2 if i % 2 else n
        total += n - 9 if n > 9 else n
    return total % 10 == 0


class PrivacyScope:
    def __init__(self):
        self.nonce = secrets.token_hex(8)
        self.forward, self.reverse = {}, {}
        self.redactions = self.masks = 0

    def redact(self, _value):
        self.redactions += 1
        return _REMOVED

    def mask(self, value):
        if not value or value == _REMOVED or _MARKER.fullmatch(value):
            return value
        if value not in self.forward:
            if len(self.forward) >= 1024:
                return self.redact(value)
            marker = f"{_PREFIX}{self.nonce}_{len(self.forward)+1}]]"
            self.forward[value] = marker
            self.reverse[marker] = value
        self.masks += 1
        return self.forward[value]

    def text(self, value):
        if not isinstance(value, str) or len(value) > 512_000:
            raise PrivacyBlocked("privacy_input_too_large")
        # Secret detection always precedes reversible identity masking.
        for secret in _configured_secrets():
            if secret in value:
                value = value.replace(secret, self.redact(secret))
        value = _PEM.sub(lambda m: self.redact(m[0]), value)
        value = _URL_CREDENTIAL.sub(lambda m: m[1] + self.redact(m[0]) + "@", value)
        value = _URL_SECRET.sub(lambda m: m[1] + self.redact(m[0]), value)
        value = _BEARER.sub(lambda m: m[1] + " " + self.redact(m[0]), value)
        value = _TOKEN.sub(lambda m: self.redact(m[0]), value)
        value = _SECRET_LABEL.sub(lambda m: m["label"] + self.redact(m["value"]), value)
        value = _CARD.sub(lambda m: self.redact(m[0]) if _luhn(m[0]) else m[0], value)
        value = _ID_LABEL.sub(lambda m: m["label"] + self.mask(m["value"].strip())
            if _REMOVED not in m["value"] else m[0], value)
        value = _EMAIL.sub(lambda m: self.mask(m[0]), value)
        value = _PHONE.sub(lambda m: self.mask(m[0]), value)
        # Also replace repeats of recognised identities elsewhere in history.
        # The bounded map is request-local and discarded on completion.
        for identity, marker in self.forward.items():
            if len(identity) >= 5 and identity in value:
                value = re.sub(r"(?<!\w)" + re.escape(identity) + r"(?!\w)", lambda _: marker, value)
        return value

    def content(self, value, depth=0):
        if depth > 24:
            raise PrivacyBlocked()
        if value is None or isinstance(value, (bool, int, float)):
            return value
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.content(v, depth+1) for v in value]
        if not isinstance(value, dict):
            raise PrivacyBlocked()
        if str(value.get("type", "")).lower() in _BINARY_TYPES or any(
                key in value for key in ("inline_data", "inlineData", "file_data", "fileData")):
            raise PrivacyBlocked("privacy_external_binary_blocked")
        out = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise PrivacyBlocked()
            if _SECRET_FIELD.search(key) and item is not None:
                out[key] = self.redact("")
            elif _PRIVATE_FIELD.fullmatch(key) and isinstance(item, str):
                safe = self.text(item)
                out[key] = safe if safe != item else self.mask(item)
            elif key == "arguments" and isinstance(item, str):
                try:
                    decoded = json.loads(item)
                except ValueError:
                    out[key] = self.text(item)
                else:
                    out[key] = json.dumps(self.content(decoded, depth+1), ensure_ascii=False)
            elif key in {"role", "type", "id", "tool_call_id", "index", "name"}:
                out[key] = item
            else:
                out[key] = self.content(item, depth+1)
        return out

    def restore(self, text):
        return _MARKER.sub(lambda m: self.reverse.get(m[0], m[0]), text)


def _protect_field(payload, field, channel):
    if not enabled() or field not in payload:
        return payload
    scope = _SCOPE.get() or PrivacyScope()
    before = scope.redactions, scope.masks
    try:
        clean = scope.content(payload[field])
    except PrivacyBlocked as exc:
        LOG.warning("VELYON_PRIVACY_BLOCK channel=%s reason=%s", channel, exc.code)
        raise
    redacted, masked = scope.redactions-before[0], scope.masks-before[1]
    if redacted or masked:
        LOG.info("VELYON_PRIVACY_EGRESS channel=%s redacted=%d masked=%d", channel, redacted, masked)
    return {**payload, field: clean}


def protect_openai(payload):
    return _protect_field(payload, "messages", "model")


def protect_gemini(payload):
    clean = _protect_field(payload, "contents", "model")
    for field in ("system_instruction", "systemInstruction"):
        clean = _protect_field(clean, field, "model")
    return clean


def protect_search(query):
    if not enabled():
        return query
    scope = PrivacyScope()
    if scope.text(query) != query or _MARKER.search(query) or _REMOVED in query:
        LOG.warning("VELYON_PRIVACY_BLOCK channel=search reason=private_search")
        raise PrivacyBlocked("privacy_search_blocked")
    return query


def require_https_endpoint(value):
    if not enabled():
        return
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme == "https" and parsed.hostname and not parsed.username
            and not parsed.password and not parsed.query and not parsed.fragment)
    except ValueError:
        valid = False
    if not valid:
        LOG.warning("VELYON_PRIVACY_BLOCK channel=model reason=insecure_endpoint")
        raise PrivacyBlocked("privacy_insecure_endpoint")


class _StreamRestore:
    def __init__(self, scope, emit):
        self.scope, self.emit, self.pending = scope, emit, ""

    def reset(self):
        self.pending = ""

    def feed(self, text):
        value = self.pending + str(text)
        self.pending = ""
        last = value.rfind(_PREFIX)
        if last >= 0 and "]]" not in value[last:] and len(value)-last <= 32:
            self.pending, value = value[last:], value[:last]
        else:
            for n in range(len(_PREFIX)-1, 0, -1):
                if value.endswith(_PREFIX[:n]):
                    self.pending, value = value[-n:], value[:-n]
                    break
        if value:
            self.emit(self.scope.restore(value))

    def finish(self):
        if self.pending:
            self.emit(self.scope.restore(self.pending))
            self.pending = ""


def protected_generation(*, velia_feature_only=False):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if (not enabled() or _SCOPE.get() is not None or
                    (velia_feature_only and not applies(kwargs.get("feature")))):
                return fn(*args, **kwargs)
            scope = PrivacyScope()
            token = _SCOPE.set(scope)
            emit = kwargs.get("on_delta")
            stream = _StreamRestore(scope, emit) if callable(emit) else None
            if stream:
                kwargs["on_delta"] = stream.feed
                reset = kwargs.get("on_reset")
                if callable(reset):
                    def reset_stream():
                        stream.reset()
                        return reset()
                    kwargs["on_reset"] = reset_stream
            try:
                result = fn(*args, **kwargs)
                if isinstance(result, dict) and isinstance(result.get("text"), str):
                    if stream and result.get("ok"):
                        stream.finish()
                    return {**result, "text": scope.restore(result["text"])}
                return result
            except PrivacyBlocked as exc:
                return {"ok": False, "text": "", "reason": exc.code,
                    "fallback_allowed": False}
            finally:
                _SCOPE.reset(token)
        return wrapped
    return decorate
