"""Opt-in closed moderation queue for signed Agentix candidates."""
import asyncio
import base64
from contextlib import closing
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from aiohttp import web
from cryptography.fernet import Fernet
from desktop.guest_store import GuestStore
from desktop.agentix_release import ReleaseSigner, ReleaseError, require
from velia_desktop_routes import AuthenticationUnavailable

LOG=logging.getLogger(__name__)
UUID=re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
AgentixError=ReleaseError
def exact(data,keys):
    require(isinstance(data,dict) and set(data)==set(keys))
class ReviewStore(GuestStore):
    def __init__(self,dsn=None,*,session_key,sqlite_path=None):
        super().__init__(dsn,sqlite_path=sqlite_path)
        require(isinstance(session_key,str) and len(session_key)>=32,"agentix_unavailable",503)
        self.secret=hashlib.sha256(b"agentix-review-owner-v1:"+session_key.encode()).digest()
        self.cipher=Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"agentix-review-data-v1:"+session_key.encode()).digest()))
    def owner(self,user):
        return hmac.new(self.secret,str(user).encode(),hashlib.sha256).hexdigest()
    def initialize(self):
        with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_agentix_review (
                id TEXT PRIMARY KEY, owner_hash TEXT NOT NULL, slot INTEGER NOT NULL CHECK(slot BETWEEN 1 AND 10),
                revision TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','reviewed','rejected')),
                updated BIGINT NOT NULL, encrypted TEXT NOT NULL, UNIQUE(owner_hash,slot))""")
            conn.commit()
    def unpack(self,row):
        ident,owner,revision,state,updated,sealed=row
        doc=json.loads(self.cipher.decrypt(sealed.encode()))
        require(doc["owner"]==owner and doc["id"]==ident,"agentix_unavailable",503)
        return {"id":ident,"revision":revision,"state":state,"updated":updated,"manifest":doc["manifest"],
                "sha256":doc["sha256"],"published":False}
    def submit(self,user,ident,receipt,signer):
        require(isinstance(ident,str) and UUID.fullmatch(ident))
        report=signer.verify(user,receipt);expected=report["manifest_sha256"];manifest=receipt["payload"]["manifest"]
        owner=self.owner(user)
        sealed=self.cipher.encrypt(json.dumps({"owner":owner,"id":ident,"manifest":manifest,"sha256":expected},ensure_ascii=False).encode()).decode()
        cols="id,owner_hash,revision,state,updated,encrypted"
        with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
            def existing():
                self.execute(cur,"SELECT "+cols+" FROM velia_agentix_review WHERE id=?",(ident,))
                row=cur.fetchone()
                if row:
                    require(row[1]==owner,"agentix_not_found",404)
                    value=self.unpack(row);require(value["sha256"]==expected,"agentix_manifest_changed",409)
                    return value
            if self.sqlite_path is not None:cur.execute("BEGIN IMMEDIATE")
            else:
                # Serialize submissions for one owner across gateway replicas.
                self.execute(cur,"SELECT pg_advisory_xact_lock(?)",(int.from_bytes(bytes.fromhex(owner[:16]),"big",signed=True),))
            found=existing()
            if found:return found
            self.execute(cur,"SELECT "+cols+" FROM velia_agentix_review WHERE owner_hash=?",(owner,))
            for row in cur.fetchall():
                value=self.unpack(row)
                if value["sha256"]==expected:return value
            for slot in range(1,11):
                self.execute(cur,"INSERT INTO velia_agentix_review(id,owner_hash,slot,revision,state,updated,encrypted) VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                             (ident,owner,slot,secrets.token_hex(16),"pending",int(time.time()),sealed))
                if cur.rowcount==1:
                    found=existing();conn.commit();return found
                found=existing()
                if found:return found
            raise AgentixError("agentix_submission_limit",429)
    def list(self,user=None):
        with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
            if user is None:self.execute(cur,"SELECT id,owner_hash,revision,state,updated,encrypted FROM velia_agentix_review WHERE state='pending' ORDER BY updated,id LIMIT 50")
            else:self.execute(cur,"SELECT id,owner_hash,revision,state,updated,encrypted FROM velia_agentix_review WHERE owner_hash=? ORDER BY updated DESC,id",(self.owner(user),))
            return [self.unpack(r) for r in cur.fetchall()]
    def decide(self,ident,revision,state,reviewer=None):
        require(state in ("reviewed","rejected"))
        with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
            sql="UPDATE velia_agentix_review SET revision=?,state=?,updated=? WHERE id=? AND revision=? AND state='pending'"
            args=(secrets.token_hex(16),state,int(time.time()),ident,revision)
            if reviewer is not None:
                sql+=" AND owner_hash<>?"
                args+=(self.owner(reviewer),)
            self.execute(cur,sql,args)
            require(cur.rowcount==1,"agentix_revision_conflict",409);conn.commit()
    def remove(self,user,ident,revision):
        with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
            self.execute(cur,"DELETE FROM velia_agentix_review WHERE owner_hash=? AND id=? AND revision=?",(self.owner(user),ident,revision))
            require(cur.rowcount==1,"agentix_revision_conflict",409);conn.commit()


def setup_agentix_review(app,*,session_for,same_origin,json_response,store=None,reviewers=None,signer=None):
    if reviewers is None:reviewers=frozenset(x.strip() for x in os.getenv("VELIA_AGENTIX_REVIEWER_IDS","").split(",") if x.strip())
    dsn=os.getenv("VELIA_WEB_GUEST_DATABASE_URL");secret=os.getenv("VELIA_WEB_SESSION_KEY")
    if store is None and os.getenv("VELIA_AGENTIX_REVIEW_ENABLED","false").lower()=="true" and reviewers and dsn and secret and len(secret)>=32:
        store=ReviewStore(dsn,session_key=secret);signer=ReleaseSigner(secret)
    enabled=bool(store and signer and reviewers)
    async def lifecycle(application):
        if enabled:await asyncio.to_thread(store.initialize)
        yield
    app.cleanup_ctx.append(lifecycle)
    slots=asyncio.Semaphore(4)
    async def handle(request):
        def respond(value,status=200):
            response=json_response(value,status);response.headers["Cache-Control"]="no-store";return response
        try:
            require(same_origin(request),"invalid_origin",403)
            session=await session_for(request);require(session,"unauthorized",401)
            data=await request.clone(client_max_size=24*1024).json()
            action=request.match_info["action"];user=session.user_id;reviewer=str(user) in reviewers
            if action=="status":
                exact(data,());result={"queue_enabled":enabled,"reviewer":bool(enabled and reviewer),"published":False}
            else:
                require(enabled,"agentix_review_disabled",503)
                require(not slots.locked(),"agentix_busy",429)
                async with slots:
                    if action=="submit":
                        exact(data,("receipt","id","confirmed"))
                        require(data["confirmed"] is True,"agentix_confirmation_required",409)
                        result=await asyncio.to_thread(store.submit,user,data["id"],data["receipt"],signer)
                    elif action=="mine":
                        exact(data,());result={"items":await asyncio.to_thread(store.list,user)}
                    elif action=="review":
                        require(reviewer,"forbidden",403);exact(data,());result={"items":await asyncio.to_thread(store.list)}
                    elif action in ("decide","remove"):
                        exact(data,("id","revision","state") if action=="decide" else ("id","revision"))
                        require(isinstance(data["id"],str) and UUID.fullmatch(data["id"]) and isinstance(data["revision"],str) and re.fullmatch(r"[a-f0-9]{32}",data["revision"]))
                        if action=="decide":
                            require(reviewer,"forbidden",403);await asyncio.to_thread(store.decide,data["id"],data["revision"],data["state"],user)
                        else:await asyncio.to_thread(store.remove,user,data["id"],data["revision"])
                        result={"published":False}
                    else:raise AgentixError("not_found",404)
            return respond({"ok":True,"result":result})
        except AgentixError as exc:return respond({"ok":False,"error":exc.code},exc.status)
        except AuthenticationUnavailable:return respond({"ok":False,"error":"agentix_unavailable"},503)
        except web.HTTPRequestEntityTooLarge:return respond({"ok":False,"error":"agentix_request_too_large"},413)
        except (ValueError,TypeError):return respond({"ok":False,"error":"agentix_invalid_manifest"},400)
        except Exception:
            LOG.warning("VELIA_AGENTIX_REVIEW_FAILED")
            return respond({"ok":False,"error":"agentix_unavailable"},503)
    app.router.add_post("/web-api/v1/agentix/review/{action:status|submit|mine|review|decide|remove}",handle)
