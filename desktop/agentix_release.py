"""Private release preflight, not publication or moderation approval.

No persistence, execution, external provider calls, or payment authority.
Receipt signature attests only to this server's bounded structural check.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import time
from aiohttp import web
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from velia_desktop_routes import AuthenticationUnavailable

POLICY="agentix-release-preflight-v1"
TTL=7*86400
REV="188344124b67d1ede8af986dae9149aa42764891"
ORIGINS={
    f"https://github.com/lobehub/lobe-chat-agents/blob/{REV}/src/{path}.json": author
    for path,author in (("turkish-english-translator","Zisan-uzum"),("copywriting","pllz7"),("startup-plan","canisminor1990"))
}
ID=re.compile(r"agentix-agent:[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}")
SECRET=re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----|\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{35})\b|\b(?:api[_ -]?key|password|secret|access[_ -]?token)\s*[:=]\s*['\"]?[A-Za-z0-9_./+=-]{12,}",re.I)
# Narrow heuristic signals; not a comprehensive content or secret scanner.
class ReleaseError(Exception):
    def __init__(self,code="agentix_release_invalid",status=400):
        self.code,self.status=code,status
        super().__init__(code)

def require(ok,code="agentix_release_invalid",status=400):
    if not ok:raise ReleaseError(code,status)

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def bounded(value,limit):
    require(isinstance(value,str) and 1<=len(value.strip())<=limit and len(value)<=limit)
    require(not any(ord(c)<32 and c not in "\n\t\r" or 0xD800<=ord(c)<=0xDFFF for c in value))
    return value.strip()

def validate_manifest(raw):
    require(isinstance(raw,dict) and set(raw)=={"agent_id","version","title","description","instruction","source","author","license"})
    require(isinstance(raw["agent_id"],str) and ID.fullmatch(raw["agent_id"]))
    require(type(raw["version"]) is int and 1<=raw["version"]<=9999)
    result={**raw,"title":bounded(raw["title"],100),"description":bounded(raw["description"],300),"instruction":bounded(raw["instruction"],1500)}
    source=raw["source"]
    if source is None:
        require(raw["author"] is None and raw["license"] is None)
    else:
        require(isinstance(source,str) and source in ORIGINS and raw["author"]==ORIGINS[source] and raw["license"]=="MIT","agentix_release_provenance")
    require(not SECRET.search("\n".join(result[k] for k in ("title","description","instruction"))),"agentix_release_secret")
    return result

class ReleaseSigner:
    def __init__(self,secret):
        require(isinstance(secret,str) and len(secret)>=32,"agentix_release_unavailable",503)
        seed=hmac.new(secret.encode(),b"velia-agentix-release-signing-v1",hashlib.sha256).digest()
        self.private=Ed25519PrivateKey.from_private_bytes(seed)
        self.owner_key=hmac.new(secret.encode(),b"velia-agentix-release-owner-v1",hashlib.sha256).digest()
        pub=self.private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
        self.key_id=hashlib.sha256(pub).hexdigest()[:24]
    def owner(self,user,agent_id):
        return hmac.new(self.owner_key,canonical([str(user),agent_id]),hashlib.sha256).hexdigest()
    def issue(self,user,raw,now=None):
        manifest=validate_manifest(raw)
        stamp=int(time.time() if now is None else now)
        payload={"schema":1,"policy":POLICY,"status":"private_candidate","manifest":manifest,
                 "manifest_sha256":hashlib.sha256(canonical(manifest)).hexdigest(),
                 "owner":self.owner(user,manifest["agent_id"]),"issued_at":stamp,"expires_at":stamp+TTL,
                 "key_id":self.key_id,"permissions":["text.draft","review","document.export"],
                 "publication_approved":False,"economic_rights":False}
        signature=base64.b64encode(self.private.sign(canonical(payload))).decode("ascii")
        return {"payload":payload,"signature":signature,"algorithm":"Ed25519"}
    def verify(self,user,receipt,now=None):
        require(isinstance(receipt,dict) and set(receipt)=={"payload","signature","algorithm"} and receipt["algorithm"]=="Ed25519")
        p=receipt["payload"];sig=receipt["signature"]
        require(isinstance(p,dict) and isinstance(sig,str) and len(sig)<=100)
        try:
            self.private.public_key().verify(base64.b64decode(sig,validate=True),canonical(p))
        except (InvalidSignature,ValueError,TypeError,UnicodeError):
            raise ReleaseError("agentix_release_signature",400) from None
        m=validate_manifest(p.get("manifest"))
        stamp=int(time.time() if now is None else now)
        require(p.get("key_id")==self.key_id and p.get("policy")==POLICY and p.get("status")=="private_candidate" and p.get("publication_approved") is False and p.get("economic_rights") is False,"agentix_release_signature")
        require(hmac.compare_digest(p["owner"],self.owner(user,m["agent_id"])),"agentix_release_owner",403)
        require(p["issued_at"]<=stamp<p["expires_at"],"agentix_release_expired",409)
        require(p["manifest_sha256"]==hashlib.sha256(canonical(m)).hexdigest(),"agentix_release_signature")
        return {"valid":True,"manifest_sha256":p["manifest_sha256"],"publication_approved":False}

def setup_agentix_release(app,*,session_for,same_origin,json_response,secret=None):
    key=secret if secret is not None else os.getenv("VELIA_WEB_SESSION_KEY","")
    signer=ReleaseSigner(key) if isinstance(key,str) and len(key)>=32 else None
    async def handle(request):
        if not same_origin(request):return json_response({"ok":False,"error":"invalid_origin"},403)
        try:
            session=await session_for(request)
            if not session:raise ReleaseError("unauthorized",401)
            require(signer is not None,"agentix_release_unavailable",503)
            data=await request.clone(client_max_size=24*1024).json()
            if request.match_info["action"]=="prepare":
                require(isinstance(data,dict) and set(data)=={"manifest","confirmed"} and data["confirmed"] is True)
                result={"receipt":signer.issue(session.user_id,data["manifest"])}
            else:
                require(isinstance(data,dict) and set(data)=={"receipt"})
                result=signer.verify(session.user_id,data["receipt"])
            response=json_response({"ok":True,**result})
            response.headers["Cache-Control"]="no-store"
            return response
        except ReleaseError as e:return json_response({"ok":False,"error":e.code},e.status)
        except AuthenticationUnavailable:return json_response({"ok":False,"error":"agentix_release_unavailable"},503)
        except (ValueError,TypeError,KeyError,web.HTTPException,UnicodeError):
            return json_response({"ok":False,"error":"agentix_release_invalid"},400)
    app.router.add_post("/web-api/v1/agentix/release/{action:prepare|verify}",handle)
