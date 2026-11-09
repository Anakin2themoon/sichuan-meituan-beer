from pathlib import Path
import csv
import pytest
from beer_system.region_collection import write_csv


def test_locked_export_keeps_current_snapshot_then_updates_primary_when_released(tmp_path,monkeypatch):
    target=tmp_path/'观测.csv';target.write_text('old snapshot',encoding='utf-8')
    original=Path.replace;locked=True
    def replace(source,destination):
        if Path(destination)==target and locked:raise PermissionError('shared preview handle')
        return original(source,destination)
    monkeypatch.setattr(Path,'replace',replace)
    rows=[{'store':'测试门店','price':None}]
    snapshot=write_csv(target,['store','price'],rows,defer_locked=True)
    assert snapshot!=target and target.read_text(encoding='utf-8')=='old snapshot'
    with snapshot.open(encoding='utf-8-sig',newline='') as handle:
        assert list(csv.DictReader(handle))==[{'store':'测试门店','price':'NULL'}]
    assert write_csv(target,['store','price'],rows,defer_locked=True)==snapshot
    assert len(list(tmp_path.glob('*.snapshot-*.csv')))==1
    locked=False
    assert write_csv(target,['store','price'],rows,defer_locked=True)==target
    assert target.read_bytes()==snapshot.read_bytes()


def test_non_deferred_call_does_not_silently_accept_locked_primary(tmp_path,monkeypatch):
    def locked(*args):raise PermissionError('locked')
    monkeypatch.setattr(Path,'replace',locked)
    with pytest.raises(PermissionError):write_csv(tmp_path/'required.csv',['x'],[{'x':'test'}])
