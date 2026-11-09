from beer_system.city_dom_scroll import local_debug_target,try_scroll_city


def test_debug_connection_is_scoped_to_the_created_loopback_forward():
    assert local_debug_target('ws://127.0.0.1:60082/devtools/page/123',60082)
    assert not local_debug_target('ws://example.com:60082/devtools/page/123',60082)
    assert not local_debug_target('ws://localhost:60083/devtools/page/123',60082)
    assert not local_debug_target('ws://localhost:60082/other',60082)


def test_other_packages_and_physical_devices_never_use_debug_scroll():
    assert not try_scroll_city('physical-device','com.sankuai.meituan','泸州市')
    assert not try_scroll_city('emulator-5554','other.app','泸州市')
