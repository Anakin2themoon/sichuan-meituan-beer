"""Province-wide scope and truthful sampling gaps; never invent delivery points."""
from .store import rows


def province_plan():
    counties = rows("""SELECT a.code,a.name,a.parent_code city_code,c.name city_name
                      FROM areas a JOIN areas c ON c.code=a.parent_code
                      WHERE a.level='district' AND c.level='city'
                      AND c.parent_code='510000' ORDER BY a.code""")
    for county in counties:
        # A location in the registry is only a candidate; UI verification is a
        # separate gate. Existing MVP has no channel-scoped location evidence.
        county["candidate_locations"] = rows(
            """SELECT id,label,status FROM locations WHERE district_code=?
               AND source NOT IN ('synthetic','fixture') ORDER BY id""", (county["code"],))
        county["channels"] = {}
        for channel in ("flash","food"):
            confirmed=rows("""SELECT DISTINCT c.location_id FROM location_channel_confirmations c
                              JOIN locations l ON l.id=c.location_id JOIN evidence e ON e.id=c.evidence_id
                              WHERE l.district_code=? AND c.channel=? AND e.channel=?
                              AND e.source='live_ui' AND e.block_reason IS NULL""",
                           (county["code"],channel,channel))
            county["channels"][channel]={"status":"address_confirmed" if confirmed else "awaiting_location_ui_evidence",
                                         "confirmed_locations":len(confirmed),"auto_queued":False}
    return {"province": "四川省", "scope": "all_accessible_shops",
            "product_target": "beer", "channels": ["flash", "food"],
            "cities": len({a["city_code"] for a in counties}),
            "counties": len(counties), "channel_county_combinations": len(counties) * 2,
            "dictionary_official_recheck": "pending",
            "platform_shop_universe_known": False, "platform_coverage_percent": None,
            "data": counties,
            "note": "区划计划不等于真实门店覆盖；待各地址各渠道 UI 确认后才能运行。"}

