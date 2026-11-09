import pytest
from appium.options.android import UiAutomator2Options
from selenium.common.exceptions import InvalidSessionIdException
from beer_system.device_session import connect_device,reuse_device_session


def options(device='test'):
    return UiAutomator2Options().load_capabilities({'platformName':'Android','appium:automationName':'UiAutomator2',
        'appium:udid':device,'appium:noReset':True})


def setup_factory(monkeypatch):
    made=[]
    class Driver:
        dead=False
        quits=0
        @property
        def current_activity(self):
            if self.dead:raise InvalidSessionIdException('expired')
            return 'test-menu'
        def quit(self):self.quits+=1
    def factory(*a,**k):
        driver=Driver();made.append(driver);return driver
    monkeypatch.setattr('beer_system.device_session.webdriver.Remote',factory)
    return made


def test_worker_reuses_connection_but_releases_it_at_scope_exit(monkeypatch):
    made=setup_factory(monkeypatch)
    with reuse_device_session() as pool:
        first=connect_device('http://local',options=options());first.quit()
        with reuse_device_session():
            second=connect_device('http://local',options=options());second.quit()
        assert len(made)==1 and made[0].quits==0 and pool.connections==1
    assert made[0].quits==1
    standalone=connect_device('http://local',options=options());standalone.quit()
    assert len(made)==2 and made[1].quits==1


def test_device_change_is_rejected_without_creating_second_session(monkeypatch):
    made=setup_factory(monkeypatch)
    with reuse_device_session():
        connect_device('http://local',options=options())
        with pytest.raises(ValueError,match='capabilities_changed'):
            connect_device('http://local',options=options('another-device'))
        assert len(made)==1


def test_only_invalid_session_is_recreated_at_controller_entry(monkeypatch):
    made=setup_factory(monkeypatch)
    with reuse_device_session() as pool:
        connect_device('http://local',options=options());made[0].dead=True;pool.menu_continuity={'store':'old'}
        connect_device('http://local',options=options())
        assert len(made)==2 and pool.connections==2 and made[0].quits==1
        assert pool.menu_continuity is None
    assert made[1].quits==1
