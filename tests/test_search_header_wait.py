import time
import pytest
from beer_system.flash_shops import wait_search_header,SEARCH_ACTIVITY,LOCATION_ID,QUERY_ID


def test_overlay_waits_without_swiping_and_accepts_restored_header(monkeypatch):
    clock=[0];calls=[]
    monkeypatch.setattr(time,'monotonic',lambda:clock[0])
    monkeypatch.setattr(time,'sleep',lambda seconds:clock.__setitem__(0,clock[0]+seconds))
    full=f'<hierarchy><node resource-id="{LOCATION_ID}" text="测试公共点"/><node resource-id="{QUERY_ID}" text="测试店"/></hierarchy>'
    class UI:
        def snapshot(self,stage):
            calls.append(stage)
            return (full if len(calls)==3 else '<hierarchy/>'),{'activity':SEARCH_ACTIVITY}
    xml,_=wait_search_header(UI(),'<hierarchy/>',{'activity':SEARCH_ACTIVITY})
    assert xml==full and clock[0]==15 and len(calls)==3


def test_persistent_obstruction_stops_after_minute(monkeypatch):
    clock=[0]
    monkeypatch.setattr(time,'monotonic',lambda:clock[0])
    monkeypatch.setattr(time,'sleep',lambda seconds:clock.__setitem__(0,clock[0]+seconds))
    class UI:
        def snapshot(self,stage):return '<hierarchy/>',{'activity':SEARCH_ACTIVITY}
    with pytest.raises(ValueError,match='occluded_after_wait'):
        wait_search_header(UI(),'<hierarchy/>',{'activity':SEARCH_ACTIVITY})
    assert clock[0]==60
