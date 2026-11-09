"""Bounded UI traversal. These engines are not validated Meituan adapters.

The real adapter consumes reviewed locators; the mock uses explicitly synthetic
pages. Results remain local review artifacts until evidence-backed persistence.
"""
from dataclasses import dataclass, field
from typing import Protocol
import hashlib
import time
import xml.etree.ElementTree as ET

from .normalizer import money
from .probe import block_reason


class Blocked(RuntimeError):
    pass


@dataclass
class Page:
    xml: str
    rows: list[dict] = field(default_factory=list)
    end: bool = False
    categories: list[str] = field(default_factory=list)
    categories_end: bool = False
    unresolved_variants: bool = False
    parse_errors: bool = False

    @property
    def fingerprint(self):
        return hashlib.sha256(self.xml.encode()).hexdigest()


class DeviceController(Protocol):
    def read(self, kind: str) -> Page: ...
    def scroll(self, kind: str) -> None: ...
    def select_category(self, name: str) -> None: ...


class LocationNavigator(Protocol):
    def confirm(self, expected: str) -> bool: ...


class ShopDiscoverer(Protocol):
    def discover(self) -> dict: ...


class MenuEnumerator(Protocol):
    def enumerate(self) -> dict: ...


def safe_read(device, kind):
    page = device.read(kind)
    reason = block_reason(page.xml)
    if reason:
        raise Blocked(reason)
    return page


def walk(device, kind, limit):
    if not 1 <= limit <= 100:
        raise ValueError("page limit must be 1..100")
    seen_pages = set()
    rows: dict[str, dict] = {}
    evidence = []
    incomplete = False
    for _ in range(limit):
        page = safe_read(device, kind)
        evidence.append(page.fingerprint)
        incomplete |= page.parse_errors or page.unresolved_variants
        for row in page.rows:
            # No merging across channel/location/shop: caller supplies those scopes.
            key = row.get("key")
            if not key:
                incomplete = True
                continue
            if key in rows and rows[key] != row:
                incomplete = True
            rows[key] = row
        if page.end:
            status = "partial_unverified_end" if incomplete else "complete"
            return {"rows": list(rows.values()), "status": status,
                    "reason": "explicit_end_with_gaps" if incomplete else "explicit_end",
                    "evidence": evidence}
        if page.fingerprint in seen_pages:
            reason = "repeated_page"
            break
        seen_pages.add(page.fingerprint)
        device.scroll(kind)
    else:
        reason = "step_limit"
    return {"rows": list(rows.values()), "status": "partial_unverified_end",
            "reason": reason, "evidence": evidence}


class BoundedShopDiscoverer:
    def __init__(self, device: DeviceController, limit=30):
        self.device, self.limit = device, limit

    def discover(self):
        # Register every shop card, without filtering by beer.
        return walk(self.device, "shops", self.limit)


class BoundedMenuEnumerator:
    def __init__(self, device: DeviceController, limit=30):
        self.device, self.limit = device, limit

    def enumerate(self):
        first = safe_read(self.device, "menu")
        categories = list(dict.fromkeys(first.categories))
        # If category list can scroll, current engine cannot prove all categories.
        complete = first.categories_end and bool(categories)
        batches = []
        if not categories:
            batches.append(walk(self.device, "menu", self.limit))
        for category in categories:
            safe_read(self.device, "menu")
            self.device.select_category(category)
            batch = walk(self.device, "menu", self.limit)
            batch["category"] = category
            batches.append(batch)
        complete &= all(b["status"] == "complete" for b in batches)
        products: dict[str, dict] = {}
        for batch in batches:
            for row in batch["rows"]:
                key = row["key"]
                if key in products and products[key] != row:
                    complete = False
                products[key] = row
        return {"status": "complete" if complete else "partial_unverified_end",
                "products": list(products.values()), "batches": batches,
                "reason": "all_categories_explicit_end" if complete else "category_or_sku_gaps"}


class MockDeviceController:
    """Synthetic-only deterministic UI transitions for offline tests."""
    def __init__(self, pages: dict[str, list[Page]]):
        self.pages = pages
        self.indices = {key: 0 for key in pages}
        self.category = None
        self.actions: list[tuple[str, str]] = []

    def read(self, kind):
        key = self.category if kind == "menu" and self.category else kind
        return self.pages[key][self.indices[key]]

    def scroll(self, kind):
        self.actions.append(("scroll", kind))
        key = self.category if kind == "menu" and self.category else kind
        self.indices[key] = min(self.indices[key] + 1, len(self.pages[key]) - 1)

    def select_category(self, name):
        self.actions.append(("category", name))
        self.category = name
        self.indices[name] = 0


class AppiumDeviceController:
    """Injected active driver, already locked by caller, reviewed profile only.

    Does not invent SKU IDs. Keys without platform IDs remain local card keys;
    variants and scrolling category lists are deliberately partial.
    """
    def __init__(self, driver, profile, delay=4):
        if profile.get("validation", {}).get("real_ui_verified") is not True:
            raise ValueError("unverified_profile")
        if driver.current_package != profile["package_name"]:
            raise Blocked("unexpected_package")
        self.driver, self.profile = driver, profile
        self.delay = max(4, delay)

    def nodes(self, root, name):
        locator = self.profile["selectors"].get(name)
        if not locator:
            return []
        attr = {"id": "resource-id", "accessibility id": "content-desc"}[locator["by"]]
        return [node for node in root.iter() if node.get(attr) == locator["value"]]

    def text(self, root, name):
        matches = self.nodes(root, name)
        return (matches[0].get("text") or matches[0].get("content-desc") or "") if len(matches) == 1 else ""

    def read(self, kind):
        if self.driver.current_package != self.profile["package_name"]:
            raise Blocked("unexpected_package")
        xml = self.driver.page_source
        reason = block_reason(xml)
        if reason:
            raise Blocked(reason)
        root = ET.fromstring(xml)
        prefix = "shop" if kind == "shops" else "product"
        cards = self.nodes(root, prefix + "_card")
        rows, keys = [], set()
        errors = not bool(cards) and not bool(self.nodes(root, kind + "_end"))
        for card in cards:
            name = self.text(card, prefix + "_name")
            variant = self.text(card, "variant_label") if kind == "menu" else ""
            address = self.text(card, "shop_address") if kind == "shops" else ""
            key = hashlib.sha256((name + "|" + variant + "|" + address).encode()).hexdigest()
            if not name or key in keys:
                errors = True
                continue
            keys.add(key)
            row = {"key": key, "name": name, "identity_confidence": "local_unverified"}
            if kind == "menu":
                raw = self.text(card, "product_price")
                row.update(price_raw=raw, current_display_price=money(raw), variant=variant)
                errors |= row["current_display_price"] is None
            else:
                row["address"] = address or None
            rows.append(row)
        categories = [(node.get("text") or node.get("content-desc") or "")
                      for node in self.nodes(root, "category")]
        return Page(xml, rows, bool(self.nodes(root, kind + "_end")), categories,
                    bool(self.nodes(root, "categories_end")),
                    bool(self.nodes(root, "variant_trigger")), errors)

    def scroll(self, kind):
        # Scroll ONLY the reviewed container, never guess screen coordinates.
        safe_read(self, kind)
        locator = self.profile["selectors"].get(kind + "_scroll")
        if not locator:
            raise Blocked("missing_scroll_container")
        elements = self.driver.find_elements(locator["by"], locator["value"])
        if len(elements) != 1:
            raise Blocked("ambiguous_scroll_container")
        time.sleep(self.delay)
        self.driver.execute_script("mobile: scrollGesture",
                                   {"elementId": elements[0].id, "direction": "down", "percent": 0.7})

    def select_category(self, name):
        safe_read(self, "menu")
        locator = self.profile["selectors"].get("category")
        if not locator:
            raise Blocked("missing_category_locator")
        matches = [e for e in self.driver.find_elements(locator["by"], locator["value"])
                   if e.text == name]
        if len(matches) != 1:
            raise Blocked("ambiguous_category")
        time.sleep(self.delay)
        matches[0].click()


class AppiumLocationNavigator:
    """Read confirmation only; native address selection remains manual until sampled."""
    def __init__(self, device):
        self.device = device

    def confirm(self, expected):
        page = safe_read(self.device, "shops")
        root = ET.fromstring(page.xml)
        actual = self.device.text(root, "selected_location")
        return bool(expected) and actual == expected


class MockLocationNavigator:
    def __init__(self, selected):
        self.selected = selected

    def confirm(self, expected):
        return bool(expected) and self.selected == expected

