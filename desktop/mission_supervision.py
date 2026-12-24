"""Small local coordinator/validator, inspired by NOCA's separation of duties.

Roles are logical workers in the existing sequential mission runner, not new
model processes. This module has no network, credentials, or executable tools.
"""
import base64
import hashlib
import re

ROLES = {
    'finance.report': 'finance', 'crm.search': 'records',
    'notebook.search': 'records', 'calendar.list': 'workspace',
    'web.search': 'research', 'shopping.find':'research', 'flight.prepare': 'travel', 'hotel.prepare': 'travel', 'trip.prepare':'travel', 'flight.flex':'travel', 'city.guide':'travel', 'local.places':'travel', 'ground.transport':'travel', 'text.draft': 'writer', 'game.build': 'builder',
    'document.export': 'builder', 'notebook.save': 'records',
    'calendar.create': 'workspace', 'gmail.draft': 'workspace',
    'review': 'review',
}
MODEL_TOOLS = {'text.draft', 'game.build'}
MAX_HISTORY = 48


def state_snapshot(m):
    return m['status'], {s['id']: s['status'] for s in m.get('steps', [])}


def record_transitions(m, previous, now):
    """Append only fixed statuses and IDs, never text or provider payloads."""
    old_status, old_steps = previous or (None, {})
    events = []
    if old_status != m['status']:
        events.append({'at': now, 'status': m['status']})
    for step in m.get('steps', []):
        if old_steps.get(step['id']) != step['status']:
            events.append({'at': now, 'step': step['id'], 'status': step['status']})
    if events:
        history = m.setdefault('history', [])
        history.extend(events)
        del history[:-MAX_HISTORY]


def inspect_result(mission, step, result):
    """Structural/receipt check, never a claim that AI conclusions are true."""
    tool = step['tool']
    data, evidence = result['data'], result['evidence']
    warnings = []
    if tool == 'text.draft':
        content = data.get('text')
        if not isinstance(content, str) or not content.strip():
            return {'status': 'invalid', 'warnings': ['empty_draft']}
        sources = set()
        for earlier in mission['steps']:
            if earlier['id'] == step['id']:
                break
            if earlier['status'] == 'completed' and earlier.get('result'):
                sources.add(earlier['id'])
        citations = set(re.findall(r'\[(s[0-9]+)\]', content))
        if citations - sources:
            warnings.append('unknown_source')
        if sources and not citations.intersection(sources):
            warnings.append('missing_source_links')
        warnings.append('semantic_review')
    elif tool == 'document.export':
        try:
            body = base64.b64decode(result['file'], validate=True)
            sha = hashlib.sha256(body).hexdigest()
            if not body or len(body) != data['bytes'] or sha != data['sha256'] or sha != evidence['sha256']:
                raise ValueError
            if not body.startswith(b'%PDF' if data['format'] == 'pdf' else b'PK'):
                raise ValueError
        except (KeyError, ValueError, TypeError):
            return {'status': 'invalid', 'warnings': ['file_integrity']}
    elif tool in {'flight.prepare','hotel.prepare','trip.prepare','flight.flex'}:
        if data.get('verified_offers') is not False or data.get('reserved') is not False or data.get('paid') is not False:
            return {'status': 'invalid', 'warnings': ['missing_receipt']}
        warnings.append('flight_search_only' if tool in {'flight.prepare','flight.flex'} else 'hotel_search_only' if tool=='hotel.prepare' else 'trip_search_only')
    elif tool == 'ground.transport':
        if any(data.get(k) is not False for k in ('reserved','paid','verified_offers','schedule_verified')):
            return {'status':'invalid','warnings':['missing_receipt']}
        warnings.append('ground_search_only')
    elif tool == 'shopping.find':
        if any(data.get(k) is not False for k in ('paid','ordered','verified_offers','background_tracking')):
            return {'status':'invalid','warnings':['missing_receipt']}
        if not data.get('results'):warnings.append('no_search_results')
    elif tool == 'local.places':
        if any(data.get(k) is not False for k in ('reserved','paid','verified_offers','opening_hours_verified','ratings_verified','inventory_verified')):
            return {'status':'invalid','warnings':['missing_receipt']}
        if not data.get('places'):warnings.append('no_search_results')
    elif tool == 'web.search'  and not data.get('results'):
        warnings.append('no_search_results')
    elif tool == 'calendar.create' and not (data.get('created') is True and data.get('event', {}).get('id')):
        return {'status': 'invalid', 'warnings': ['missing_receipt']}
    elif tool == 'gmail.draft' and not (data.get('draft_id') and data.get('sent') is False):
        return {'status': 'invalid', 'warnings': ['missing_receipt']}
    elif tool == 'notebook.save' and data.get('saved') is not True:
        return {'status': 'invalid', 'warnings': ['missing_receipt']}
    elif tool == 'review' and data.get('approved') is not True:
        return {'status': 'invalid', 'warnings': ['missing_receipt']}
    return {'status': 'review' if warnings else 'checked', 'warnings': warnings}


def public_supervision(m):
    steps = m.get('steps', [])
    return {
        'mode': 'sequential',
        'roles': list(dict.fromkeys(ROLES[s['tool']] for s in steps if s['tool'] in ROLES)),
        'model_steps': sum(s['tool'] in MODEL_TOOLS for s in steps),
        'model_steps_done': sum(s['tool'] in MODEL_TOOLS and s['status'] == 'completed' for s in steps),
        'search_steps': sum(s['tool'] in {'shopping.find','web.search','flight.prepare','hotel.prepare','trip.prepare','flight.flex','city.guide','local.places','ground.transport'} for s in steps),
        'model_step_dispatches': sum(s.get('dispatch_count', 0) for s in steps if s['tool'] in MODEL_TOOLS),
        'dispatches': sum(s.get('dispatch_count', 0) for s in steps),
        'history': list(m.get('history', [])),
        'history_available': 'history' in m,
    }
