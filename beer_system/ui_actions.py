"""Small native UI actions that survive an observed input re-render, without retries."""
from .probe import block_reason


def fill_unique_edit_text(driver, element, text):
    # Selecting an input by its old text is unstable: clear() changes that
    # selector immediately. Reacquire the sole observed EditText after clear.
    class_name = element.get_attribute("className")
    resource_id = element.get_attribute("resourceId")
    # UiAutomator2 reports an absent MSC input ID as the literal string "null".
    # It is not a real resource-id and must not become an id selector.
    if resource_id in {None,"","null","None","undefined"}:
        resource_id=None
    if class_name != "android.widget.EditText":
        raise RuntimeError("input_is_not_observed_edit_text")
    element.clear()
    if block_reason(driver.page_source):
        raise RuntimeError("blocked_after_input_clear")
    fields = driver.find_elements("id", resource_id) if resource_id else driver.find_elements("class name", class_name)
    if len(fields) != 1:
        raise RuntimeError("input_after_clear_is_ambiguous")
    fields[0].send_keys(text)

