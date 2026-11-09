"""Durable single-device work leases; expired UI context always needs review."""
import json
from datetime import datetime, timedelta
from uuid import uuid4
from .store import connect, digest, now, rows
from .device_gate import assert_device_allowed

KINDS = {'native_address', 'food_directory', 'food_menu'}
TERMINAL = {'partial', 'complete', 'needs_review', 'blocked'}


def enqueue(kind, device_id, channel, scope_key, payload):
    if kind not in KINDS or channel not in {'food', 'flash'}:
        raise ValueError('unsupported_collection_task')
    if not device_id or not scope_key or not isinstance(payload, dict):
        raise ValueError('task_device_scope_payload_required')
    if channel != 'food':
        raise ValueError('flash_execution_adapter_not_verified')
    required = {'native_address': 'target_id', 'food_directory': 'confirmation_id', 'food_menu': 'shop_id'}[kind]
    if not payload.get(required) or (kind == 'food_menu' and not payload.get('confirmation_id')):
        raise ValueError('task_context_missing')
    value = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    if len(value) > 16000:
        raise ValueError('task_payload_too_large')
    key = digest('collection-task', kind, device_id, channel, scope_key)
    with connect() as db:
        changed = db.execute('''INSERT OR IGNORE INTO collection_tasks
            (id,kind,device_id,channel,scope_key,payload_json,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,'queued',?,?)''',
            (key, kind, device_id, channel, scope_key, value, now(), now())).rowcount
        existing = db.execute('SELECT payload_json FROM collection_tasks WHERE id=?', (key,)).fetchone()
        if existing['payload_json'] != value:
            raise ValueError('task_scope_payload_conflict')
        if changed:
            db.execute('INSERT INTO collection_task_events(task_id,status,created_at) VALUES(?,\'queued\',?)', (key, now()))
    return {'task_id': key, 'created': bool(changed), 'auto_running': False}


def recover_expired(device_id):
    """Do not blindly replay navigation after a process crash or long UI stall."""
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        stale = db.execute("SELECT id FROM collection_tasks WHERE device_id=? AND status='running' AND lease_expires_at<=?",
                           (device_id, now())).fetchall()
        for task in stale:
            db.execute("UPDATE collection_tasks SET status='needs_review',reason='lease_expired_context_requires_review',lease_token=NULL,lease_expires_at=NULL,updated_at=? WHERE id=?", (now(), task['id']))
            db.execute("INSERT INTO collection_task_events(task_id,status,reason,created_at) VALUES(?,'needs_review','lease_expired_context_requires_review',?)", (task['id'], now()))
    return len(stale)


def claim(device_id, lease_seconds=900):
    if not 60 <= lease_seconds <= 3600:
        raise ValueError('lease_seconds_requires_60_to_3600')
    assert_device_allowed(device_id)
    recover_expired(device_id)
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        assert_device_allowed(device_id)
        if db.execute("SELECT 1 FROM collection_tasks WHERE device_id=? AND status='running'", (device_id,)).fetchone():
            return None
        task = db.execute("SELECT * FROM collection_tasks WHERE device_id=? AND status='queued' ORDER BY created_at,id LIMIT 1",
                          (device_id,)).fetchone()
        if not task:
            return None
        token = uuid4().hex
        # Store all times in the same offset as store.now for lexical comparisons.
        expires = (datetime.fromisoformat(now()) + timedelta(seconds=lease_seconds)).isoformat(timespec='seconds')
        db.execute("UPDATE collection_tasks SET status='running',lease_token=?,lease_expires_at=?,attempt_count=attempt_count+1,updated_at=? WHERE id=?",
                   (token, expires, now(), task['id']))
        db.execute("INSERT INTO collection_task_events(task_id,status,created_at) VALUES(?,'running',?)", (task['id'], now()))
        return {**dict(task), 'lease_token': token, 'status': 'running', 'lease_expires_at': expires}


def checkpoint(task_id, token, value):
    encoded = json.dumps(value, ensure_ascii=False)
    if len(encoded) > 100000:
        raise ValueError('checkpoint_too_large')
    with connect() as db:
        if not db.execute("UPDATE collection_tasks SET checkpoint_json=?,updated_at=? WHERE id=? AND lease_token=? AND status='running' AND lease_expires_at>?",
                          (encoded, now(), task_id, token, now())).rowcount:
            raise ValueError('task_lease_lost')


def finish(task_id, token, status, result):
    if status not in TERMINAL:
        raise ValueError('invalid_task_result_status')
    reason = result.get('reason')
    with connect() as db:
        if not db.execute("UPDATE collection_tasks SET status=?,result_json=?,reason=?,lease_token=NULL,lease_expires_at=NULL,updated_at=? WHERE id=? AND lease_token=? AND status='running' AND lease_expires_at>?",
                          (status, json.dumps(result, ensure_ascii=False), reason, now(), task_id, token, now())).rowcount:
            raise ValueError('task_lease_lost')
        db.execute('INSERT INTO collection_task_events(task_id,status,reason,created_at) VALUES(?,?,?,?)',
                   (task_id, status, reason, now()))


def cancel(task_id):
    with connect() as db:
        if not db.execute("UPDATE collection_tasks SET status='cancelled',updated_at=? WHERE id=? AND status='queued'", (now(), task_id)).rowcount:
            raise ValueError('only_queued_task_can_be_cancelled')
        db.execute("INSERT INTO collection_task_events(task_id,status,created_at) VALUES(?,'cancelled',?)", (task_id, now()))


def summary():
    return {'states': rows('SELECT kind,status,count(*) count FROM collection_tasks GROUP BY kind,status'),
            'auto_running': False, 'expired_task_policy': 'needs_review'}
