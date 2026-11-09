import json
import pytest
from beer_system import collection_control as control


@pytest.mark.parametrize('state', ['paused', 'blocked', None, 'typo'])
def test_pause_and_unknown_states_stop_collection(tmp_path, monkeypatch, state):
    monkeypatch.setattr(control, 'ROOT', tmp_path)
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data/collection_pause.json').write_text(json.dumps({'status': state}), encoding='utf-8')
    with pytest.raises(control.CollectionPaused):
        control.assert_collection_enabled()


def test_explicit_active_and_old_installation(tmp_path, monkeypatch):
    monkeypatch.setattr(control, 'ROOT', tmp_path)
    control.assert_collection_enabled()
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data/collection_pause.json').write_text('{"status":"active"}', encoding='utf-8-sig')
    control.assert_collection_enabled()


def test_corrupt_state_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(control, 'ROOT', tmp_path)
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data/collection_pause.json').write_text('{', encoding='utf-8')
    with pytest.raises(control.CollectionPaused, match='unreadable'):
        control.assert_collection_enabled()


def test_region_entry_stops_before_loading_or_connecting(tmp_path, monkeypatch):
    from beer_system.detail_region_worker import run_region_details
    monkeypatch.setattr(control, 'ROOT', tmp_path)
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data/collection_pause.json').write_text('{"status":"paused"}', encoding='utf-8')
    with pytest.raises(control.CollectionPaused):
        run_region_details('not-a-batch')
