import pytest
from beer_system.collection_queue import enqueue, claim, checkpoint, finish, recover_expired, cancel
from beer_system.store import connect, rows


def task(scope='a', device='test-device'):
    return enqueue('food_menu', device, 'food', scope, {'shop_id': 's', 'confirmation_id': 'c'})['task_id']


def test_idempotency_and_conflicting_payload():
    first = task()
    assert task() == first
    assert len(rows('SELECT * FROM collection_tasks')) == 1
    with pytest.raises(ValueError, match='scope_payload_conflict'):
        enqueue('food_menu','test-device','food','a',{'shop_id':'other','confirmation_id':'c'})


def test_one_active_lease_per_device_and_token_ownership():
    task(); task('b')
    lease = claim('test-device')
    assert lease and claim('test-device') is None
    with pytest.raises(ValueError, match='lease_lost'):
        checkpoint(lease['id'], 'wrong', {})
    checkpoint(lease['id'], lease['lease_token'], {'category': '酒水', 'page': 2})
    finish(lease['id'], lease['lease_token'], 'partial', {'reason': 'step_limit'})
    assert claim('test-device')['id'] != lease['id']


def test_expired_context_never_automatically_replays():
    key = task(); lease = claim('test-device')
    with connect() as db:
        db.execute("UPDATE collection_tasks SET lease_expires_at='2000-01-01T00:00:00+08:00' WHERE id=?", (key,))
    assert recover_expired('test-device') == 1
    assert claim('test-device') is None
    assert rows('SELECT status FROM collection_tasks')[0]['status'] == 'needs_review'
    with pytest.raises(ValueError, match='lease_lost'):
        finish(key, lease['lease_token'], 'complete', {})


def test_device_stop_preserves_queued_work(monkeypatch):
    task()
    import beer_system.collection_queue as module
    def stopped(_): raise RuntimeError('device_blocked_manual_review_required')
    monkeypatch.setattr(module, 'assert_device_allowed', stopped)
    with pytest.raises(RuntimeError, match='device_blocked'):
        claim('test-device')
    assert rows('SELECT status FROM collection_tasks')[0]['status'] == 'queued'


def test_cancel_only_pending_and_other_device_isolation():
    key = task()
    assert claim('another-device') is None
    cancel(key)
    assert claim('test-device') is None
    with pytest.raises(ValueError, match='only_queued'):
        cancel(key)


@pytest.mark.parametrize('kind,channel,payload', [
    ('unknown','food',{}), ('food_menu','flash',{'shop_id':'s','confirmation_id':'c'}),
    ('food_menu','food',{'shop_id':'s'}), ('food_directory','food',{}),
])
def test_reject_unavailable_adapter_or_missing_context(kind,channel,payload):
    with pytest.raises(ValueError):
        enqueue(kind,'device','food' if channel=='food' else channel,'scope',payload)
