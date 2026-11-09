from pathlib import Path
from types import SimpleNamespace
from datetime import datetime,timedelta
import pytest
from beer_system.settings import ROOT
from beer_system.evidence import read_capture
from beer_system.device_session import reuse_device_session,observe_device_screen
from beer_system.menu_identity import remember_menu_continuity,menu_continuity_identity


STORE='酒时送·啤酒·红酒.洋酒（天府广场店）'
DEVICE='emulator-5554'


def evidence():
    ids=['269b4c1c0f414c39a422d4c8f25fa186','e8cbb4fb889d402e96f57d290ec419bb',
         '453f8ba9ac4b443d9313dc9b2390affb','395b4d140ea44781bf73226322953d06']
    paths=[ROOT/'data/captures'/(id+'.xml') for id in ids]
    if not all(p.exists() for p in paths):pytest.skip('local identity evidence not packaged')
    return paths


def driver_for(pool):
    driver=SimpleNamespace(session_id='test-session',quit=lambda:None)
    pool.driver=driver
    return driver


def test_exact_recorded_menu_continues_without_guessing_store_from_products():
    proof,last,current,changed=evidence()
    with reuse_device_session() as pool:
        driver=driver_for(pool)
        remember_menu_continuity(driver,DEVICE,STORE,proof,last)
        assert menu_continuity_identity(driver,DEVICE,STORE,current)==proof
        assert menu_continuity_identity(driver,DEVICE,'another-store',current) is None
        assert menu_continuity_identity(driver,DEVICE,STORE,changed) is None
        with pytest.raises(ValueError,match='wrong_store'):
            remember_menu_continuity(driver,DEVICE,'another-store',proof,last)


@pytest.mark.parametrize('update',[
    {'activity':'com.sankuai.waimai.bussiness.order.confirm.OrderConfirmActivity'},
    {'activity':'com.meituan.msc.modules.container.MSCTransparentActivity'},
    {'blocked':True}, {'package':'another.app'}, {'action_error':'failed'},
])
def test_leaving_menu_or_block_invalidates_continuity(update):
    proof,last,current,_=evidence()
    with reuse_device_session() as pool:
        driver=driver_for(pool);remember_menu_continuity(driver,DEVICE,STORE,proof,last)
        observe_device_screen(driver,{'activity':'com.meituan.msc.modules.container.MSCActivity',
                                     'package':'com.sankuai.meituan','blocked':False,**update})
        assert pool.menu_continuity is None
        assert menu_continuity_identity(driver,DEVICE,STORE,current) is None


def test_fresh_driver_and_expired_anchor_cannot_continue_old_identity(monkeypatch):
    import beer_system.menu_identity as module
    proof,last,current,_=evidence()
    assert menu_continuity_identity(SimpleNamespace(session_id='unowned'),DEVICE,STORE,current) is None
    current_xml,current_meta=read_capture(current)
    current_meta={**current_meta,'observed_at':(datetime.fromisoformat(read_capture(proof)[1]['observed_at'])+
                                               timedelta(seconds=901)).isoformat()}
    real=module.read_capture
    monkeypatch.setattr(module,'read_capture',lambda path:(current_xml,current_meta) if Path(path)==current else real(path))
    with reuse_device_session() as pool:
        driver=driver_for(pool);remember_menu_continuity(driver,DEVICE,STORE,proof,last)
        assert menu_continuity_identity(driver,DEVICE,STORE,current) is None
