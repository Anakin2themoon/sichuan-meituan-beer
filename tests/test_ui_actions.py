import pytest
from beer_system.ui_actions import fill_unique_edit_text


class OldInput:
    def __init__(self,driver):
        self.driver=driver
    def get_attribute(self,name):
        return "android.widget.EditText" if name=="className" else None
    def clear(self):
        self.driver.cleared=True
    def send_keys(self,text):
        raise AssertionError("old input cannot be reused after re-render")


class FreshInput:
    def __init__(self,driver):
        self.driver=driver
    def send_keys(self,text):
        self.driver.typed=text


class Driver:
    page_source="<hierarchy/>"
    def __init__(self,count=1):
        self.cleared=False
        self.typed=None
        self.count=count
    def find_elements(self,by,value):
        assert self.cleared and by=="class name" and value=="android.widget.EditText"
        return [FreshInput(self) for _ in range(self.count)]


def test_fill_reacquires_after_clear():
    driver=Driver()
    fill_unique_edit_text(driver,OldInput(driver),"示例公共地点")
    assert driver.typed=="示例公共地点"


def test_fill_does_not_guess_between_multiple_inputs():
    driver=Driver(2)
    with pytest.raises(RuntimeError,match="ambiguous"):
        fill_unique_edit_text(driver,OldInput(driver),"示例公共地点")
    assert driver.typed is None


def test_fill_stops_if_validation_appears_after_clear():
    driver=Driver()
    driver.page_source='<node text="身份核实"/>'
    with pytest.raises(RuntimeError,match="blocked_after_input_clear"):
        fill_unique_edit_text(driver,OldInput(driver),"示例公共地点")
    assert driver.typed is None


@pytest.mark.parametrize('missing_id',['null','None','undefined',''])
def test_absent_msc_id_string_uses_unique_edit_text(missing_id):
    class MscInput(OldInput):
        def get_attribute(self,name):
            return 'android.widget.EditText' if name=='className' else missing_id
    driver=Driver()
    fill_unique_edit_text(driver,MscInput(driver),'示例公共地点')
    assert driver.typed=='示例公共地点'

