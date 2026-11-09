import pytest
import beer_system.live_address as live


@pytest.mark.parametrize('recovers',[True,False])
def test_picker_skeleton_wait_is_readonly_and_bounded(monkeypatch,recovers):
    ui=live.FoodNativeAddressUI.__new__(live.FoodNativeAddressUI)
    ui.cfg={'home_activity':'home','poi_activity':'picker','city_section_marker':'城市',
            'address_input_id':'input','address_placeholder':'搜索您的收货地址'}
    elapsed=[0];calls=[]
    monkeypatch.setattr(live.time,'monotonic',lambda:elapsed[0])
    monkeypatch.setattr(live.time,'sleep',lambda seconds:elapsed.__setitem__(0,elapsed[0]+seconds))
    monkeypatch.setattr(live,'public_search_scope',lambda root,cfg:root if root.get('ready')=='yes' else None)
    def snapshot(stage):
        calls.append(stage)
        return ('<hierarchy ready="yes"/>' if recovers and elapsed[0]>=10 else '<hierarchy/>',{'activity':'picker'})
    ui.snapshot=snapshot
    ui.mutate=lambda *args,**kwargs:pytest.fail('loading must not click')
    if recovers:
        ui.open_picker();assert elapsed[0]==10
    else:
        with pytest.raises(live.NavigationStop):ui.open_picker()
        assert elapsed[0]==60
    assert 'food_native_picker_controls_wait' in calls
