"""Agentix API management adapter over the existing Developer Portal.

No new key store, provider calls, payment ledger or live key issuance.
Mobile bearer authentication supplies ownership. Only the account/usage
test scopes are self-service in this adapter.
"""
import asyncio
import json
import os
import re
from aiohttp import web
from services.developer_portal_service import (
    DeveloperPortalError, create_user_api_project, get_user_developer_overview,
    issue_user_api_key, revoke_user_api_key, rotate_user_api_key,
)

SCOPES=("account:read","usage:read")
KEY_PATTERN=re.compile(r"da_test_[A-Za-z0-9_-]{43}")
MAX_BODY=4096


def enabled():
    return os.getenv("VELIA_AGENTIX_API_PLATFORM_ENABLED","").strip().lower()=="true"


def select_fields(row, fields):
    return {key:row[key] for key in fields if key in row}


def public_key(row, reveal=False):
    result=select_fields(row,("id","client_id","name","environment","key_prefix","scopes","status"))
    if reveal:
        raw=row.get("raw_key")
        if result.get("environment")!="test" or not isinstance(raw,str) or not KEY_PATTERN.fullmatch(raw):
            raise ValueError("unexpected_key")
        result["raw_key"]=raw
    return result


def public_project(row):
    out=select_fields(row,("id","name","status","daily_request_limit","monthly_request_limit",
        "rate_limit_per_minute","credit_balance","usage_today","usage_month"))
    out["keys"]=[public_key(k) for k in row.get("keys",[])]
    return out


def positive_id(value):
    if type(value) is not int or not 0<value<=2**53-1:
        raise ValueError("invalid_id")
    return value


def name(value):
    if not isinstance(value,str) or not 1<=len(value.strip())<=80:
        raise ValueError("invalid_name")
    return value.strip()


def perform(action, account, data):
    if action=="overview":
        row=get_user_developer_overview(account)
        return {"projects":[public_project(p) for p in row.get("projects",[])],
                "scopes":list(SCOPES),"models_enabled":False,"live_keys_enabled":False,
                "limits":select_fields(row.get("limits",{}),("projects_per_user","keys_per_project"))}
    if action=="project" and set(data)=={"name"}:
        return {"project":public_project(create_user_api_project(account,name(data["name"])))}
    if action=="key" and set(data)=={"project_id","name"}:
        return {"key":public_key(issue_user_api_key(user_id=account,client_id=positive_id(data["project_id"]),
                    name=name(data["name"]),scopes=list(SCOPES)),True)}
    if action in ("revoke","rotate") and set(data)=={"key_id"}:
        key_id=positive_id(data["key_id"])
        # Never rotate an existing live or expanded-scope credential through this adapter.
        row=get_user_developer_overview(account)
        key=next((k for p in row.get("projects",[]) for k in p.get("keys",[]) if k.get("id")==key_id),None)
        if not key or key.get("environment")!="test" or not set(key.get("scopes") or ()).issubset(SCOPES):
            raise DeveloperPortalError("key_not_found")
        if action=="revoke":
            if not revoke_user_api_key(user_id=account,key_id=key_id):
                raise DeveloperPortalError("key_not_found")
            return {"revoked":True}
        return {"key":public_key(rotate_user_api_key(user_id=account,key_id=key_id),True)}
    raise ValueError("invalid_request")


def setup_agentix_api_platform(app, *, require_auth, api_available):
    slots=asyncio.Semaphore(4)
    def response(payload,status=200):
        return web.json_response(payload,status=status,headers={"Cache-Control":"no-store",
            "X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer"})
    async def handle(request):
        if not enabled() or not api_available():
            return response({"ok":False,"error":"agentix_api_disabled"},503)
        try:
            auth=await asyncio.to_thread(require_auth,request)
            if not auth:
                return response({"ok":False,"error":"unauthorized"},401)
            account=positive_id(int(auth["user_id"]))
            action=request.match_info["action"]
            if request.method=="GET" and action=="overview":
                data={}
            elif request.method=="POST" and action in ("project","key","rotate","revoke"):
                if request.content_type!="application/json":
                    return response({"ok":False,"error":"json_required"},415)
                raw=bytearray()
                async for chunk in request.content.iter_chunked(1024):
                    raw.extend(chunk)
                    if len(raw)>MAX_BODY:
                        return response({"ok":False,"error":"request_too_large"},413)
                data=json.loads(raw)
                if not isinstance(data,dict):
                    raise ValueError("invalid_request")
            else:
                return response({"ok":False,"error":"not_found"},404)
            async with slots:
                result=await asyncio.to_thread(perform,action,account,data)
            return response({"ok":True,**result},201 if action in ("project","key","rotate") else 200)
        except DeveloperPortalError as exc:
            return response({"ok":False,"error":str(exc.code)},409)
        except (ValueError,TypeError,KeyError):
            return response({"ok":False,"error":"invalid_request"},400)
        except Exception:
            return response({"ok":False,"error":"agentix_api_unavailable"},503)
    app.router.add_route("*","/mobile-api/v1/agentix/api-platform/{action:overview|project|key|rotate|revoke}",handle)
