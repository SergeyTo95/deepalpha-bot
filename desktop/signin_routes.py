"""Browser OAuth and email verification, using the existing VELIA session."""
import asyncio
import hashlib
import logging
import hmac
import json
import os
import re
import secrets
from base64 import urlsafe_b64encode
from urllib.parse import urlencode

from aiohttp import web
from cryptography.fernet import InvalidToken

from desktop.auth_admission import AuthAdmission
from desktop.mission_schema import MissionError
from velia_desktop_routes import AuthenticationUnavailable

AUTHORITY = "/mobile-api/v1/auth/web-signin"
CALLBACK = "/web-api/v1/auth/google/callback"
GOOGLE_COOKIE = "__Host-velia-google-flow"
EMAIL_COOKIE = "__Host-velia-email-flow"
TRANSFER_COOKIE = "__Host-velia-google-transfer"
TRANSFER_TTL = 300
TRANSFER_PROOF = re.compile(r"[A-Za-z0-9_-]{1,255}\.[0-9]{1,12}\.[0-9a-f]{64}")
FLOW_TTL = 600
OPAQUE = re.compile(r"[A-Za-z0-9_-]{43}")
ERRORS = {"signin_rate_limit", "signin_invalid_email", "signin_invalid_code",
          "signin_delivery_failed", "signin_identity_in_use", "signin_unavailable",
          "signin_google_failed", "signin_transfer_expired", "unauthorized"}


def setup_signin_routes(app, *, origin, cipher, same_origin, session_for, upstream, json_response,
                        complete_signin, project_checks=None):
    starts = AuthAdmission(attempts=8, concurrent=4)
    verifies = AuthAdmission(attempts=30, concurrent=6)

    def error(code, status):
        return json_response({"ok": False, "error": code}, status)

    async def authority(action, **fields):
        key = os.getenv("VELIA_WEB_SIGNIN_KEY", "")
        if not OPAQUE.fullmatch(key):
            return 503, {"ok": False, "error": "signin_unavailable"}
        return await upstream("POST", AUTHORITY, token=key, data={"action": action, **fields})

    async def options():
        status, data = await authority("options")
        if status != 200 or data.get("ok") is not True:
            return False, None
        google = data.get("google")
        if (not isinstance(google, dict) or google.get("redirect_uri") != origin + CALLBACK
                or not isinstance(google.get("client_id"), str)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,256}", google["client_id"])):
            google = None
        return data.get("email") is True, google

    def save_flow(response, name, flow, ttl=FLOW_TTL):
        token = cipher.encrypt(json.dumps({"kind": name, **flow}).encode()).decode()
        response.set_cookie(name, token, max_age=ttl, secure=True, httponly=True, samesite="Lax", path="/")

    def read_flow(request, name, ttl=FLOW_TTL):
        token = request.cookies.get(name, "")
        if not token or len(token) > 2048:
            return {}
        try:
            value = json.loads(cipher.decrypt(token.encode(), ttl=ttl))
            return value if isinstance(value, dict) and value.get("kind") == name else {}
        except (InvalidToken, ValueError, TypeError):
            return {}

    def clear_flow(response, name):
        response.set_cookie(name, "", max_age=0, secure=True, httponly=True, samesite="Lax", path="/")

    def redirect(result):
        return web.Response(status=303, headers={"Location": "/?" + urlencode({"signin": result}),
                            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    async def link_session(request, linking):
        current = await session_for(request)
        if linking:
            if current:
                return current
        elif current is None:
            return None
        raise PermissionError()

    async def list_methods(request):
        try:
            email, google = await options()
        except AuthenticationUnavailable:
            return error("signin_unavailable", 503)
        return json_response({"ok": True, "email": email, "google": google is not None})

    def check_redirect(response=None):
        if response is None:
            response = redirect("signin_google_failed")
        response.headers["Location"] = "/check"
        return response

    async def record(request, check, state, stage, device=None):
        await asyncio.to_thread(project_checks.callback, check, project_checks.actor(request), state,
                                stage=stage, device=device)

    async def start_google(request, body):
        is_check = "check" in body
        expected = {"link", "check"} if is_check else {"link"}
        if set(body) != expected or type(body["link"]) is not bool or is_check and (body["link"] or not project_checks):
            return error("signin_invalid_request", 400)
        member = await link_session(request, body["link"])
        state = secrets.token_urlsafe(32)
        check = None
        if is_check:
            try:
                check = await asyncio.to_thread(project_checks.claim, body["check"], project_checks.actor(request), state)
            except MissionError as exc:
                return error(exc.code, exc.status)
        try:
            _, google = await options()
        except AuthenticationUnavailable:
            google = None
        if not google:
            if check:
                try:
                    await record(request, check, state, "unavailable")
                except MissionError:
                    pass
            return error("signin_unavailable", 503)
        verifier = secrets.token_urlsafe(32)
        challenge = urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            **google, "response_type": "code", "scope": "openid email profile", "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
        })
        response = json_response({"ok": True, "url": url})
        flow = {"state": state, "verifier": verifier, "member": member.user_id if member else None}
        if member:
            flow["session"] = member.id
            clear_flow(response, TRANSFER_COOKIE)
        if check:
            flow["check"] = check
        save_flow(response, GOOGLE_COOKIE, flow)
        return response

    async def finish_google(request):
        result = "signin_google_failed"
        flow = read_flow(request, GOOGLE_COOKIE)
        state, code = request.query.get("state", ""), request.query.get("code", "")
        if not flow or not OPAQUE.fullmatch(state) or not hmac.compare_digest(state, flow["state"]):
            return redirect(result)
        check = flow.get("check") if project_checks else None

        async def failed(outcome, stage="failed"):
            if not check:
                return redirect(outcome)
            try:
                await record(request, check, state, stage)
            except MissionError:
                pass
            return check_redirect()

        try:
            if check:
                try:
                    await record(request, check, state, "returned")
                except MissionError:
                    return check_redirect()
            if not code or len(code) > 2048:
                return await failed(result, "cancelled" if request.query.get("error") == "access_denied" else "failed")
            if not verifies.admit(request):
                return await failed("signin_rate_limit")
            async with verifies.slots:
                member = await link_session(request, flow["member"] is not None)
                if (member.user_id if member else None) != flow["member"] or (
                        member and flow.get("session", member.id) != member.id):
                    return await failed("unauthorized")
                device = "velia-web:" + secrets.token_hex(16)
                fields = {"link_token": member.access, "allow_transfer": True} if member else {}
                status, data = await authority("google_verify", code=code, verifier=flow["verifier"], device_id=device, **fields)
                if status != 200 or data.get("ok") is not True:
                    return await failed(data.get("error") if data.get("error") in ERRORS else result)
                if member:
                    proof = data.get("transfer_proof")
                    if isinstance(proof, str) and TRANSFER_PROOF.fullmatch(proof):
                        response = redirect("google_transfer_review")
                        save_flow(response, TRANSFER_COOKIE, {"member": member.user_id,
                            "session": member.id, "proof": proof}, ttl=TRANSFER_TTL)
                        return response
                    return redirect("linked" if data.get("linked") is True else result)
                completed = await complete_signin(request, data, device, redirect("signed_in"))
                if completed.status != 303:
                    return await failed(result)
                if check:
                    try:
                        await record(request, check, state, "signed_in", device)
                    except Exception:
                        logging.getLogger(__name__).error("VELIA_PROJECT_CHECK_RESULT_FAILED")
                    return check_redirect(completed)
                return completed
        except PermissionError:
            return await failed("unauthorized")
        except AuthenticationUnavailable:
            return await failed("signin_unavailable")
        except Exception:
            if not check:
                raise
            logging.getLogger(__name__).error("VELIA_PROJECT_CHECK_CALLBACK_FAILED")
            return check_redirect()

    async def google_callback(request):
        response = await finish_google(request)
        clear_flow(response, GOOGLE_COOKIE)
        return response

    async def confirm_google_transfer(request, body):
        if set(body) != {"confirm"} or type(body["confirm"]) is not bool:
            return error("signin_invalid_request", 400)
        if not body["confirm"]:
            response = json_response({"ok": True})
        else:
            flow = read_flow(request, TRANSFER_COOKIE, ttl=TRANSFER_TTL)
            if not flow:
                return error("signin_transfer_expired", 409)
            member = await link_session(request, True)
            if flow.get("member") != member.user_id or flow.get("session") != member.id:
                return error("unauthorized", 401)
            status, data = await authority("google_transfer_confirm",
                link_token=member.access, proof=flow["proof"])
            if status == 200 and data.get("ok") is True and data.get("linked") is True:
                response = json_response({"ok": True, "linked": True})
            else:
                code = data.get("error")
                response = error(code if code in ERRORS else "signin_unavailable",
                                 status if status >= 400 else 503)
        clear_flow(response, TRANSFER_COOKIE)
        return response

    async def start_email(request, body):
        if set(body) != {"email", "link"} or type(body["link"]) is not bool:
            return error("signin_invalid_request", 400)
        member = await link_session(request, body["link"])
        fields = {"link_token": member.access} if member else {}
        status, data = await authority("email_start", email=body["email"], **fields)
        if status != 200 or data.get("ok") is not True:
            return error(data.get("error") if data.get("error") in ERRORS else "signin_unavailable", status)
        challenge = data.get("challenge")
        if not isinstance(challenge, str) or not OPAQUE.fullmatch(challenge):
            return error("signin_unavailable", 503)
        response = json_response({"ok": True})
        save_flow(response, EMAIL_COOKIE, {"challenge": challenge, "member": member.user_id if member else None})
        return response

    async def verify_email(request, body):
        if set(body) != {"code"} or not isinstance(body["code"], str) or not re.fullmatch(r"[0-9]{8}", body["code"]):
            return error("signin_invalid_code", 400)
        flow = read_flow(request, EMAIL_COOKIE)
        if not flow:
            return error("signin_invalid_code", 401)
        member = await link_session(request, flow["member"] is not None)
        if (member.user_id if member else None) != flow["member"]:
            return error("unauthorized", 401)
        fields = {"link_token": member.access} if member else {}
        device = "velia-web:" + secrets.token_hex(16)
        status, data = await authority("email_verify", challenge=flow["challenge"], code=body["code"], device_id=device, **fields)
        if status != 200 or data.get("ok") is not True:
            return error(data.get("error") if data.get("error") in ERRORS else "signin_unavailable", status)
        if member:
            if data.get("linked") is not True:
                return error("signin_unavailable", 503)
            response = json_response({"ok": True, "linked": True})
        else:
            response = await complete_signin(request, data, device)
        clear_flow(response, EMAIL_COOKIE)
        return response

    def post(handler, admission):
        async def handle(request):
            if not same_origin(request):
                return error("invalid_origin", 403)
            if not admission.admit(request):
                return error("signin_rate_limit", 429)
            async with admission.slots:
                try:
                    body = await request.json()
                    if not isinstance(body, dict):
                        return error("signin_invalid_request", 400)
                    return await handler(request, body)
                except PermissionError:
                    return error("unauthorized", 401)
                except AuthenticationUnavailable:
                    return error("signin_unavailable", 503)
                except (ValueError, TypeError):
                    return error("signin_invalid_request", 400)
        return handle

    app.router.add_get("/web-api/v1/auth/methods", list_methods)
    app.router.add_post("/web-api/v1/auth/google/start", post(start_google, starts))
    app.router.add_get(CALLBACK, google_callback, allow_head=False)
    app.router.add_post("/web-api/v1/auth/google/transfer", post(confirm_google_transfer, verifies))
    app.router.add_post("/web-api/v1/auth/email/start", post(start_email, starts))
    app.router.add_post("/web-api/v1/auth/email/verify", post(verify_email, verifies))
