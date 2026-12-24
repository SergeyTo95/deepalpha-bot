"""Explicit mobile feature routes exposed through the encrypted Web session."""
import asyncio
import json
import hashlib
import re
import threading
import time
from html import unescape
from aiohttp import ClientError, ClientSession, ClientTimeout, web
from velia_desktop_routes import AuthenticationUnavailable

ROUTES = [["GET","projects"],["GET","projects/{projectId}"],["POST","projects"],["PATCH","projects/{projectId}"],["GET","project-resources"],["POST","project-resources"],["PATCH","project-resources/{resourceId}"],["GET","medical/status"],["GET","medical/cases"],["POST","medical/cases"],["GET","medical/cases/{caseId}"],["POST","medical/cases/{caseId}/study/begin"],["POST","medical/cases/{caseId}/study/complete"],["POST","medical/cases/{caseId}/research"],["GET","research/status"],["GET","research/missions"],["POST","research/missions"],["GET","research/missions/{missionId}"],["GET","research/missions/{missionId}/sources"],["GET","research/missions/{missionId}/evidence-claims"],["GET","research/missions/{missionId}/claims"],["GET","research/missions/{missionId}/reports"],["GET","research/missions/{missionId}/scientific-alerts"],["GET","research/claims/{claimId}/timeline"],["POST","research/missions/{missionId}/literature"],["POST","research/missions/{missionId}/synthesize"],["POST","research/missions/{missionId}/reports"],["POST","research/missions/{missionId}/runs"],["POST","research/scientific-alerts/{alertId}/acknowledge"],["GET","profile"],["PATCH","profile"],["GET","plugins"],["PATCH","plugins"],["GET","studio/status"],["GET","studio/sessions"],["POST","studio/sessions"],["GET","studio/sessions/{sessionId}"],["GET","studio/sessions/{sessionId}/messages"],["POST","studio/sessions/{sessionId}/assets"],["POST","studio/sessions/{sessionId}/generate"],["GET","usage"],["GET","agent/status"],["GET","agent/tools"],["POST","agent/jobs"],["GET","agent/jobs/{jobId}"],["POST","agent/jobs/{jobId}/actions/{actionId}/approve"],["POST","agent/jobs/{jobId}/actions/{actionId}/reject"],["POST","agent/jobs/{jobId}/run"],["GET","agent/connectors/google-calendar/status"],["GET","agent/connectors/google-calendar/connect"],["DELETE","agent/connectors/google-calendar"],["GET","agents/status"],["GET","agents/capabilities"],["GET","agents"],["POST","agents"],["DELETE","agents/{agentId}"],["GET","agents/{agentId}/conversations"],["POST","agents/{agentId}/conversations"],["GET","developer/projects"],["GET","developer/factory/status"],["GET","developer/autopilot/status"],["GET","developer/autopilot/ci/status"],["GET","developer/autopilot/review/status"],["GET","developer/autopilot/merge-policy/status"],["GET","developer/autopilot/missions"],["POST","developer/autopilot/missions"],["POST","developer/autopilot/missions/{missionId}/activate"],["POST","developer/autopilot/missions/{missionId}/pause"],["GET","developer/autopilot/missions/{missionId}/tasks"],["POST","developer/autopilot/missions/{missionId}/tasks"],["POST","developer/autopilot/tasks/{taskId}/cancel"],["GET","developer/autopilot/missions/{missionId}/runs"],["GET","developer/autopilot/runs/{runId}/ci"],["GET","developer/autopilot/runs/{runId}/reviews"],["GET","developer/autopilot/runs/{runId}/merge-policy"]]
ROUTES += [("GET", "pulse"), ("POST", "pulse"), ("GET", "pulse/settings"), ("PATCH", "pulse/settings"), ("POST", "pulse/{item_id}"), ("DELETE", "pulse/{item_id}"), ("POST", "pulse/notifications/{notification_id}/read")]
ROUTES += [("GET", "notebook"), ("PUT", "notebook")]
ROUTES += [("GET", "economy/me"), ("GET", "economy/catalog")]
ROUTES += [(method, "notebook/materials/{material_id}") for method in ("GET", "PUT", "DELETE")]
ROUTES += [("GET", "nutrition/status"), ("GET", "nutrition/conversations"), ("POST", "nutrition/conversations"), ("GET", "nutrition/diary"), ("DELETE", "nutrition/diary")]
ROUTES += [("GET", "chat-topics"), ("POST", "chat-topics"), ("GET", "conversations/{conversation_id}")]
# Studio observes the existing Factory; its execution and approval endpoints stay private to their original clients.
ROUTES += [
    ("GET", "developer/factory/team"),
    ("GET", "developer/factory/workspaces"),
    ("GET", "developer/factory/workspaces/{workspaceId}/executions"),
]
ROUTES += [("GET", "developer/status"), ("POST", "developer/github/disconnect"), ("POST", "developer/github/web-install-url"),
           ("GET", "developer/installations"), ("GET", "developer/repositories"), ("POST", "developer/projects")]
ROUTES += [("GET", "agents/{agentId}"), ("PATCH", "agents/{agentId}")]
ROUTES += [("PATCH", "conversations/{conversation_id}"), ("POST", "conversations/{conversation_id}/share"), ("GET","conversation-tree"), ("POST","conversations/{conversation_id}/branches"), ("GET","conversations/{conversation_id}/team"), ("PATCH","conversations/{conversation_id}/team")]
ROUTES += [("GET", "agent/schedules/status"), ("GET", "agent/schedules"), ("POST", "agent/schedules"),
           ("GET", "agent/schedules/{scheduleId}"), ("POST", "agent/schedules/{scheduleId}/enable"),
           ("POST", "agent/schedules/{scheduleId}/disable"), ("DELETE", "agent/schedules/{scheduleId}")]
ROUTES += [("GET", "research/missions/{missionId}/runs"), ("GET", "research/runs/{runId}"),
           ("POST", "research/runs/{runId}/cancel")]
ROUTES += [
    ("GET", "developer/projects/{projectId}/pull-requests"),
    ("GET", "developer/projects/{projectId}/pr-reviews"),
    ("POST", "developer/projects/{projectId}/pr-reviews"),
    ("GET", "developer/projects/{projectId}/pr-reviews/{reviewId}"),
    ("POST", "developer/projects/{projectId}/pr-reviews/{reviewId}/publish"),
    ("GET", "developer/projects/{projectId}/cloud-shell"),
    ("GET", "developer/projects/{projectId}/test-runs"),
    ("POST", "developer/projects/{projectId}/test-runs"),
    ("GET", "developer/projects/{projectId}/test-runs/latest"),
]
ROUTES += [("DELETE","attachments/{attachment_id}")]
# TRON invoice creation is gated by the upstream payment authority.
ROUTES += [("GET","economy/usdt/catalog"),("GET","economy/usdt/history"),
           ("GET","economy/usdt/intents/{reference}"),("POST","economy/usdt/intents"),
           ("GET","agentix/developer/dashboard"),("GET","agentix/developer/earnings"),
           ("GET","agentix/developer/payout-history")]
ROUTES += [("POST", "deepalpha/csv/analyze")]
ROUTES += [("POST", "medical/evidence")]
_DEEPALPHA_CAPACITY = threading.BoundedSemaphore(2)
PATTERNS = [(method, re.compile(re.sub(r"\{[^}]+\}", "[A-Za-z0-9_-]{1,128}", path) + r"\Z"))
            for method, path in ROUTES]
BINARY_ROUTES = [
    ("POST", re.compile(r"conversations/[A-Za-z0-9_-]{1,128}/attachments\Z")),
    ("POST", re.compile(r"studio/sessions/[A-Za-z0-9_-]{1,128}/assets\Z")),
    ("PUT", re.compile(r"medical/cases/[A-Za-z0-9_-]{1,128}/study/chunks/[0-9]{1,6}\Z")),
    ("GET", re.compile(r"studio-assets/[A-Za-z0-9_-]{1,128}/content\Z")),
    ("GET", re.compile(r"media/(?:images|videos|music)/[A-Za-z0-9_-]{1,128}/content\Z")),
]
PATTERNS += [
    ('GET', re.compile(r'economy/creem/(?:catalog|account|upgrade-plus)\Z')),
    ('POST', re.compile(r'economy/creem/(?:checkout|portal|upgrade-plus)\Z')),
    ('GET', re.compile(r'economy/creem-test/(?:catalog|account)\Z')),
    ('POST', re.compile(r'economy/creem-test/(?:checkout|upgrade-plus)\Z')),
]
QUERY_KEYS = {"offset", "limit", "conversation_id", "mode", "kind", "project_id", "before_revision", "unread_only", "client_request_id", "user_id", "expires", "signature", "installation_id"}
SENSITIVE = {
    "accesstoken", "refreshtoken", "idtoken", "apikey", "apitoken", "providerapikey",
    "authorization", "clientsecret", "webhooksecret", "privatekey",
    "workerurl", "workertoken", "workerapikey",
}
PULSE_SECRETARY_REF = re.compile(r'secretary:([a-f0-9-]{36}:[a-f0-9-]{36})\Z')
PULSE_READ = re.compile(r'pulse/notifications/([a-f0-9-]{36})/read\Z')
PULSE_TUTOR_REF = re.compile(r'tutor:([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\Z')
PULSE_MISSION_REF = re.compile(r'mission:([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\Z')


# The provider only ever receives one deployment-defined topic, never health
# records, chat messages, attachment text, a user identifier or arbitrary input.
MEDICAL_PUBLIC_TOPICS = {
    "iron": '(TITLE_ABS:"iron deficiency" AND TITLE_ABS:ferritin)',
    "headache": '(TITLE_ABS:migraine OR TITLE_ABS:headache)',
    "back": '(TITLE_ABS:"low back pain")',
    "sleep": '(TITLE_ABS:insomnia)',
    "blood_pressure": '(TITLE_ABS:hypertension AND TITLE_ABS:measurement)',
    "digestion": '(TITLE_ABS:"irritable bowel syndrome")',
    "thyroid": '(TITLE_ABS:hypothyroidism AND TITLE_ABS:testing)',
    "glucose": '(TITLE_ABS:HbA1c AND TITLE_ABS:diagnosis)',
}
_EPMC_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
_MEDICAL_EVIDENCE_CACHE = {}
_MEDICAL_EVIDENCE_LOCK = asyncio.Lock()


def medical_public_evidence_rows(data):
    values = data.get("resultList", {}).get("result", []) if isinstance(data, dict) else []
    if not isinstance(values, list):
        return []
    rows, seen = [], set()
    for item in values[:8]:
        if not isinstance(item, dict) or item.get("source") != "MED":
            continue
        pmid = str(item.get("pmid") or item.get("id") or "")
        types = item.get("pubTypeList")
        raw = types.get("pubType", []) if isinstance(types, dict) else []
        types = {str(x).casefold() for x in raw[:30]} if isinstance(raw, list) else set()
        label = next((t for t in ("practice guideline", "systematic review", "meta-analysis") if t in types), None)
        if not label or any("retract" in t or "expression of concern" in t for t in types):
            continue
        if not re.fullmatch(r"[1-9][0-9]{0,8}", pmid) or pmid in seen or item.get("isOpenAccess") != "Y":
            continue
        text = lambda value: " ".join(unescape(re.sub(r"<[^>]{0,500}>", " ", str(value or "")[:32000])).split())
        title, excerpt = text(item.get("title"))[:240], " ".join(text(item.get("abstractText")).split()[:22])[:320]
        if not title or not excerpt:
            continue
        seen.add(pmid)
        year = str(item.get("pubYear") or "")
        rows.append({"pmid": pmid, "title": title, "year": year if re.fullmatch(r"[0-9]{4}", year) else "",
                     "kind": label, "excerpt": excerpt, "url": "https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/"})
        if len(rows) >= 4:
            break
    return rows


async def medical_public_evidence(topic):
    if topic not in MEDICAL_PUBLIC_TOPICS:
        raise ValueError("unknown_topic")
    async with _MEDICAL_EVIDENCE_LOCK:
        cached = _MEDICAL_EVIDENCE_CACHE.get(topic)
        if cached and cached[0] > time.monotonic():
            if cached[1] is None:
                raise TimeoutError("source_unavailable")
            return cached[1]
        params = {
            "query": 'SRC:MED AND OPEN_ACCESS:Y AND (PUB_TYPE:"practice guideline" OR PUB_TYPE:"systematic review" OR PUB_TYPE:"meta-analysis") NOT PUB_TYPE:"retracted publication" AND ' + MEDICAL_PUBLIC_TOPICS[topic],
            "format": "json", "resultType": "core", "pageSize": "8",
        }
        try:
            async with ClientSession(timeout=ClientTimeout(total=6, connect=2)) as client:
                async with client.get(_EPMC_URL, params=params, allow_redirects=False,
                                      headers={"Accept": "application/json"}) as response:
                    if response.status != 200 or response.content_type != "application/json":
                        raise ValueError("source_unavailable")
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(16384):
                        body.extend(chunk)
                        if len(body) > 650000:
                            raise ValueError("source_response_too_large")
                    result = medical_public_evidence_rows(json.loads(body))
        except (ClientError, TimeoutError, ValueError, TypeError, AttributeError):
            _MEDICAL_EVIDENCE_CACHE[topic] = (time.monotonic() + 60, None)
            raise TimeoutError("source_unavailable") from None
        _MEDICAL_EVIDENCE_CACHE[topic] = (time.monotonic() + 1800, result)
        return result


def pulse_mission_resource(entry):
    resource = entry.get('resource') if isinstance(entry, dict) else None
    if not isinstance(resource, dict) or resource.get('kind') != 'chat':
        return
    match = PULSE_MISSION_REF.fullmatch(str(resource.get('id', '')))
    if match:
        entry['resource'] = {'kind': 'mission', 'id': match[1]}
        return
    match = PULSE_SECRETARY_REF.fullmatch(str(resource.get('id', '')))
    if match:
        entry['resource'] = {'kind': 'secretary', 'id': match[1]}
        return
    match = PULSE_TUTOR_REF.fullmatch(str(resource.get('id', '')))
    if match:
        entry['resource'] = {'kind': 'tutor', 'id': match[1]}

def safe_result(value):
    if isinstance(value, dict):
        return {key: safe_result(item) for key, item in value.items()
                if key.lower().replace("_", "").replace("-", "") not in SENSITIVE}
    if isinstance(value, list):
        return [safe_result(v) for v in value]
    return value

def route_allowed(method, path):
    if path.startswith('pulse/push/'):
        return (method,path) in {('GET','pulse/push/config'),('POST','pulse/push/devices'),('POST','pulse/push/receipt')} or bool(method=='DELETE' and re.fullmatch(r'pulse/push/devices/[a-f0-9-]{36}',path))
    if path.startswith('pulse/') and path!='pulse/settings':
        return bool((method in {'POST','DELETE'} and re.fullmatch(r'pulse/[a-f0-9-]{36}',path)) or (method=='POST' and re.fullmatch(r'pulse/notifications/[a-f0-9-]{36}/read',path)))
    return any(method == verb and pattern.fullmatch(path) for verb, pattern in PATTERNS)

async def secretary_pulse_snapshot(store, session, account, result, upstream):
    snapshot = await asyncio.to_thread(store.pulse_snapshot, session.user_id)
    legacy = snapshot["legacy"]
    old_items = [item for item in result.get("items", []) if item.get("item_id") in legacy
                 and item.get("resource") == legacy[item["item_id"]] and item.get("state") == "active"]

    async def retire(item):
        data = {"account": account, "action": "cancel", "revision": item["revision"],
                "occurrence_at": item.get("action_at") or item.get("due_at")}
        try:
            await asyncio.wait_for(upstream("POST", "/mobile-api/v1/pulse/" + item["item_id"],
                                           token=session.access, data=data), 4)
        except (TimeoutError, AuthenticationUnavailable):
            pass  # A future authenticated visit can reconcile a stale transport again.

    await asyncio.gather(*(retire(item) for item in old_items[:4]))
    result["items"] = [item for item in result.get("items", []) if item.get("item_id") not in legacy]
    notices = result.get("notifications", [])
    result["secretary_links"] = {notice["id"]: legacy[notice["item_id"]] for notice in notices
                                 if notice.get("id") and notice.get("item_id") in legacy}
    result["notifications"] = [notice for notice in notices if notice.get("item_id") not in legacy]
    result["notifications"].extend(snapshot["notifications"])
    result["secretary_attention"] = snapshot["attention"]
    return result


def setup_feature_routes(app, *, session_for, same_origin, upstream, json_response, binary_upstream=None, origin="",
                         secretary_store=None, project_checks=None):
    from desktop.platform_status import setup_platform_status
    setup_platform_status(app, session_for=session_for, upstream=upstream, json_response=json_response)
    async def relay(request):
        def error(code, status):
            return json_response({"ok": False, "error": code}, status)
        path = request.match_info["path"]
        binary = any(request.method == verb and pattern.fullmatch(path) for verb, pattern in BINARY_ROUTES)
        if not route_allowed(request.method, path) and not binary:
            return error("feature_route_not_found", 404)
        query_keys = QUERY_KEYS | ({"q", "category"} if request.method == "GET" and path == "agents/capabilities" else set())
        if set(request.query) - query_keys or any(len(v) > 256 for v in request.query.values()):
            return error("invalid_request", 400)
        if request.method != "GET":
            if binary:
                valid = (request.headers.get("Origin") == origin
                    and request.headers.get("X-Velia-Request") == "1"
                    and request.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin")
            else:
                valid = same_origin(request)
            if not valid:
                return error("invalid_origin", 403)
        try:
            session = await session_for(request)
            if not session:
                return error("unauthorized", 401)
            if path == "medical/evidence":
                if request.query_string or request.content_length is None or request.content_length > 150:
                    return error("invalid_request", 400)
                body = await request.json()
                if (not isinstance(body, dict) or set(body) != {"topic"} or not isinstance(body["topic"], str)
                        or body["topic"] not in MEDICAL_PUBLIC_TOPICS):
                    return error("invalid_request", 400)
                try:
                    rows = await asyncio.wait_for(medical_public_evidence(body["topic"]), 7)
                except TimeoutError:
                    return error("medical_evidence_unavailable", 503)
                return json_response({"ok": True, "sources": rows, "limited": True}, 200)
            target = "/mobile-api/v1/" + path
            if path.startswith("studio-assets/"):
                target = "/api/mobile/studio/assets/" + path.split("/")[1] + "/content"
            elif path.startswith("media/"):
                target = "/api/mobile/" + path.removeprefix("media/")
            if 'user_id' in request.query and request.query['user_id'] != str(session.user_id):
                return error('unauthorized', 403)
            if request.query_string:
                from urllib.parse import urlencode
                target += "?" + urlencode(list(request.query.items()))
            if binary:
                if binary_upstream is None:
                    return error("feature_unavailable", 503)
                return await binary_upstream(request, target, session.access)
            data = None
            if request.method != "GET":
                if path == 'notebook' or path.startswith('notebook/materials/'):
                    limit = 7 * 1024 * 1024 + 4096 if path.startswith('notebook/materials/') else 710000
                    body = bytearray()
                    async for chunk in request.content.iter_chunked(16384):
                        body.extend(chunk)
                        if len(body) > limit:return error('request_too_large', 413)
                    data = json.loads(body)
                elif path == 'deepalpha/csv/analyze':
                    body = bytearray()
                    async for chunk in request.content.iter_chunked(4096):
                        body.extend(chunk)
                        if len(body) > 132 * 1024:
                            return error('request_too_large', 413)
                    data = json.loads(body)
                else:
                    data = await request.json()
                if not isinstance(data, dict):
                    return error("invalid_request", 400)
            if (path == 'notebook' or path.startswith('notebook/materials/') or path == 'pulse' or path.startswith('pulse/')) and request.method != 'GET':
                account = hashlib.sha256((origin + ':' + str(session.user_id)).encode()).hexdigest()[:24]
                if data.get('account') != account:return error('notebook_owner_changed', 403)
            if path == 'economy/usdt/intents' and request.method == 'POST':
                owner = hashlib.sha256((origin + ':' + str(session.user_id)).encode()).hexdigest()[:24]
                if data.pop('account', None) != owner:
                    return error('account_changed', 409)
                if set(data) != {'product_code', 'network', 'idempotency_key'}:
                    return error('invalid_request', 400)
            if path == 'deepalpha/csv/analyze':
                owner = hashlib.sha256((origin + ':' + str(session.user_id)).encode()).hexdigest()[:24]
                if data.pop('account', None) != owner:
                    return error('account_changed', 409)
                from desktop.deepalpha_csv import analyze
                def bounded():
                    if not _DEEPALPHA_CAPACITY.acquire(blocking=False):
                        return None
                    try:
                        return analyze(data)
                    finally:
                        _DEEPALPHA_CAPACITY.release()
                try:
                    analysis = await asyncio.to_thread(bounded)
                except (ValueError, ArithmeticError):
                    return error('deepalpha_csv_invalid_history', 422)
                if analysis is None:
                    return error('deepalpha_busy', 429)
                return json_response({"ok": True, "analysis": analysis}, 200)
            if path == 'pulse' and request.method == 'POST':
                resource = data.get('resource')
                if isinstance(resource, dict) and resource.get('kind') in ('mission', 'tutor'):
                    kind = resource['kind']
                    ref = kind + ':' + str(resource.get('id', ''))
                    pattern = PULSE_MISSION_REF if kind == 'mission' else PULSE_TUTOR_REF
                    if set(resource) != {'kind', 'id'} or not pattern.fullmatch(ref):
                        return error('pulse_resource_invalid', 400)
                    # Pulse accepts chat references with opaque IDs. Gateways
                    # resolve this namespaced variant through the owned task API.
                    data['resource'] = {'kind': 'chat', 'id': ref}
            if path=='pulse/push/devices' and request.method=='POST':data={**data,'origin':origin}
            key = request.headers.get('Idempotency-Key')
            if key and not re.fullmatch(r'[A-Za-z0-9:_-]{8,128}', key):
                return error('invalid_request', 400)
            read_match = PULSE_READ.fullmatch(path) if request.method == "POST" else None
            if project_checks and read_match and await asyncio.to_thread(
                    project_checks.read_pulse, session.user_id, read_match[1]):
                return json_response({"ok": True, "account": account}, 200)
            if secretary_store and read_match and await asyncio.to_thread(
                    secretary_store.read_pulse_notice, session.user_id, read_match[1]):
                return json_response({"ok": True, "account": account}, 200)
            status, result = await upstream(request.method, target, token=session.access, data=data,
                **({'idempotency_key': key} if key else {}))
            if (path == 'notebook' or path == 'pulse' or path.startswith('pulse/')) and isinstance(result, dict) and result.get('ok'):
                result = {**result, 'account':hashlib.sha256((origin + ':' + str(session.user_id)).encode()).hexdigest()[:24]}
                if path == 'pulse' or path.startswith('pulse/'):
                    pulse_mission_resource(result.get('item'))
                    for key in ('items', 'notifications'):
                        for entry in result.get(key) or ():
                            pulse_mission_resource(entry)
                    if secretary_store and request.method == "GET" and path == "pulse":
                        result = await secretary_pulse_snapshot(secretary_store, session, result["account"], result, upstream)
                    if project_checks and request.method == "GET" and path == "pulse":
                        reports = await asyncio.to_thread(project_checks.pulse, session.user_id)
                        result["notifications"] = [*result.get("notifications", []), *reports]
            return json_response(safe_result(result), status)
        except web.HTTPRequestEntityTooLarge:
            return error("request_too_large", 413)
        except (ValueError, UnicodeDecodeError):
            return error("invalid_request", 400)
        except AuthenticationUnavailable:
            return error("feature_unavailable", 503)
    # Origin is derived from the same trusted config used by the session adapter.
    app.router.add_route("*", "/web-api/v1/features/{path:.*}", relay)
