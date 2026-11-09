from contextlib import nullcontext
import pytest
import beer_system.chengdu_collection as module
import beer_system.diagnostics as diagnostics
from beer_system.location_navigation import NavigationStop


def fake_navigation(monkeypatch,package):
    from appium import webdriver
    cfg=module.profile();commands=[];actions=[]
    class Driver:
        current_package=package
        closed=False
        def update_settings(self,*a):pass
        def find_elements(self,*a):return [object()]
        def quit(self):self.closed=True
    driver=Driver()
    class UI:
        def __init__(self,*a,**kw):self.cfg={'poi_activity':'poi','home_activity':'food'}
        def snapshot(self,stage):
            if driver.current_package!=cfg['package_name']:raise NavigationStop('needs_review','unexpected_package')
            return '<hierarchy/>',{'package':cfg['package_name'],'activity':cfg['main_activity']}
        def mutate(self,*a,**kw):actions.append(a)
    def command(args):
        commands.append(args)
        if 'start' in args:driver.current_package=cfg['package_name']
        return {'ok':True,'output':'versionName='+cfg['app_version']}
    monkeypatch.setenv('ANDROID_UDID','test-device')
    monkeypatch.setattr(module,'device_lock',lambda *a:nullcontext())
    monkeypatch.setattr(module,'assert_device_allowed',lambda *a:None)
    monkeypatch.setattr(module.time,'sleep',lambda *a:None)
    monkeypatch.setattr(module,'FoodNativeAddressUI',UI)
    monkeypatch.setattr(diagnostics,'command',command)
    monkeypatch.setattr(webdriver,'Remote',lambda *a,**kw:driver)
    return driver,commands,actions,cfg


def test_known_launcher_reopens_only_configured_meituan_main(monkeypatch):
    driver,commands,actions,cfg=fake_navigation(monkeypatch,'com.google.android.apps.nexuslauncher')
    assert module.navigate('food')=={'status':'food_home'}
    launches=[c for c in commands if 'start' in c]
    assert len(launches)==1 and launches[0][-1]==cfg['package_name']+'/'+cfg['main_activity']
    assert len(actions)==1 and driver.closed


def test_unrelated_app_is_not_relaunched_or_operated(monkeypatch):
    driver,commands,actions,cfg=fake_navigation(monkeypatch,'unrelated.example.app')
    with pytest.raises(NavigationStop):module.navigate('food')
    assert not any('start' in c for c in commands) and not actions and driver.closed


def test_blocked_device_cannot_use_launcher_recovery(monkeypatch):
    driver,commands,actions,cfg=fake_navigation(monkeypatch,'com.google.android.apps.nexuslauncher')
    def blocked(*a):raise RuntimeError('device_blocked_manual_review_required')
    monkeypatch.setattr(module,'assert_device_allowed',blocked)
    with pytest.raises(RuntimeError,match='manual_review'):module.navigate('food')
    assert not commands and not actions


@pytest.mark.parametrize('resolved',[True,False])
def test_category_navigation_still_requires_resolved_address_before_binding(monkeypatch,resolved):
    driver,commands,actions,cfg=fake_navigation(monkeypatch,module.profile()['package_name'])
    binds=[]
    class UI:
        def __init__(self,*a,**kw):
            self.cfg={'poi_activity':'poi','home_activity':'food'}
            self.last_path='main'
            self.category=False
        def snapshot(self,stage):
            return self.state()
        def state(self):
            address='公共广场' if self.category and resolved else '定位中…'
            xml='<hierarchy><node resource-id="'+cfg['flash_address_id']+'" text="'+address+'"/></hierarchy>'
            return xml,{'package':cfg['package_name'],'activity':cfg['directory_activity'] if self.last_path!='main' else cfg['main_activity']}
        def mutate(self,by,selector,stage,activity):
            actions.append(stage)
            self.category=stage=='alcohol_specialist_category'
            self.last_path=stage
            return self.state()
    monkeypatch.setattr(module,'FoodNativeAddressUI',UI)
    def bind(*a):
        binds.append(a)
        return {'city_context_id':'context'}
    monkeypatch.setattr(module,'bind_visible_city',bind)
    if resolved:
        assert module.navigate('flash')['category_available']
        assert len(binds)==1
    else:
        with pytest.raises(ValueError,match='flash_address_not_ready'):module.navigate('flash')
        assert not binds
    assert 'alcohol_specialist_category' in actions and driver.closed
