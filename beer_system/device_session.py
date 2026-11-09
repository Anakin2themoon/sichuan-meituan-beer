"""Reuse one Appium connection inside one serial region worker only.

Device locks and UI/gate checks remain in each controller. Outside the explicit
worker context, connections keep their original dedicated-session lifecycle.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from appium import webdriver
from selenium.common.exceptions import InvalidSessionIdException

_current_pool=ContextVar('region_device_session_pool',default=None)


class _Lease:
    def __init__(self,driver):self._driver=driver
    def __getattr__(self,name):return getattr(self._driver,name)
    def quit(self):pass  # The serial worker context owns the real session.


class DeviceSessionPool:
    def __init__(self):self.driver=None;self.key=None;self.connections=0;self.menu_continuity=None

    def connect(self,*args,**kwargs):
        options=kwargs.get('options')
        if options is None:raise ValueError('pooled_device_options_required')
        caps=options.to_capabilities()
        if not caps.get('appium:udid') or caps.get('appium:noReset') is not True:
            raise ValueError('pooled_session_requires_named_device_no_reset')
        key=(args[0] if args else kwargs.get('command_executor'),
             *(caps.get(k) for k in ['platformName','appium:automationName','appium:udid',
                                    'appium:appPackage','appium:appActivity','browserName']))
        if self.key is not None and key!=self.key:raise ValueError('pooled_device_capabilities_changed')
        if self.driver is not None:
            try:self.driver.current_activity  # Read-only session liveness check.
            except InvalidSessionIdException:
                try:self.driver.quit()
                except Exception:pass
                self.driver=None
                self.menu_continuity=None
        if self.driver is None:
            self.driver=webdriver.Remote(*args,**kwargs);self.key=key;self.connections+=1
        return _Lease(self.driver)

    def close(self):
        driver=self.driver;self.driver=None;self.menu_continuity=None
        if driver is not None:driver.quit()


def connect_device(*args,**kwargs):
    pool=_current_pool.get()
    return pool.connect(*args,**kwargs) if pool is not None else webdriver.Remote(*args,**kwargs)


def device_session_pool(driver):
    pool=_current_pool.get()
    session_id=getattr(driver,'session_id',None)
    return pool if pool is not None and pool.driver is not None and session_id is not None and session_id==getattr(pool.driver,'session_id',None) else None


def observe_device_screen(driver,metadata):
    pool=device_session_pool(driver)
    if pool is not None and (metadata.get('activity')!='com.meituan.msc.modules.container.MSCActivity'
                             or metadata.get('package')!='com.sankuai.meituan' or metadata.get('blocked')
                             or metadata.get('action_error')):
        pool.menu_continuity=None


@contextmanager
def reuse_device_session():
    existing=_current_pool.get()
    if existing is not None:
        yield existing;return
    pool=DeviceSessionPool();token=_current_pool.set(pool)
    try:yield pool
    finally:
        _current_pool.reset(token)
        pool.close()
