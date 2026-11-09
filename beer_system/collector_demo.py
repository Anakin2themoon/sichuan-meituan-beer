"""Offline multi-shop acceptance harness; never writes live_ui facts."""
from .collector import Page, MockDeviceController, BoundedShopDiscoverer, BoundedMenuEnumerator
from .normalizer import classify_beer
from .store import now


def collect_demo(channel):
    listing = MockDeviceController({"shops": [
        Page("<synthetic-list-1/>", [{"key": "demo-1", "name": "示例便利店（非真实）"}]),
        Page("<synthetic-list-end/>", [{"key": "demo-2", "name": "示例饭店（非真实）"}], end=True),
    ]})
    discovery = BoundedShopDiscoverer(listing).discover()
    menus = {
        "demo-1": {
            "menu": [Page("<synthetic-categories/>", categories=["饮料", "食品"], categories_end=True)],
            "饮料": [Page("<synthetic-drinks/>", [{"key": "beer-500", "name": "示例雪花啤酒500ml", "current_display_price": "5.00"}]),
                     Page("<synthetic-drinks-end/>", [{"key": "beer-330", "name": "示例雪花啤酒330ml", "current_display_price": "3.00"}], end=True)],
            "食品": [Page("<synthetic-food-end/>", [{"key": "snack", "name": "示例饼干"}], end=True)],
        },
        "demo-2": {
            "menu": [Page("<synthetic-categories/>", categories=["主食"], categories_end=True)],
            "主食": [Page("<synthetic-rice-end/>", [{"key": "rice", "name": "示例米饭"}], end=True)],
        },
    }
    visits = []
    for shop in discovery["rows"]:
        result = BoundedMenuEnumerator(MockDeviceController(menus[shop["key"]])).enumerate()
        beer = [p for p in result["products"] if classify_beer(p["name"]) == "beer"]
        visits.append({"shop": shop, **result, "beer_products": beer,
                       "beer_status": "visible_beer" if beer else "no_beer_found_completed"
                       if result["status"] == "complete" else "unknown"})
    return {"origin": "synthetic", "notice": "仅用于离线流程验收，不是美团页面或数据",
            "channel": channel, "location": "示例采样点（非真实）", "observed_at": now(),
            "discovery": discovery, "visits": visits}

