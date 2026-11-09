from fastapi.testclient import TestClient
from beer_system.app import app


def test_registry_has_pinned_sources_without_claiming_province_completion():
    data=TestClient(app).get('/api/v1/system/integrations').json()
    assert data['end_to_end_sichuan_verified'] is False
    assert len(data['repositories'])==10
    assert all(len(r['reviewed_commit'])==40 for r in data['repositories'])
    integrated={r['repository'] for r in data['repositories'] if r['status']=='integrated'}
    assert integrated=={'openatx/uiautomator2','campfire-code/meituan-store-collector'}
    assert not any(r['checkout_scripts_executed'] for r in data['repositories'])
