"""Native address sampling plan. Targets are queries, never fabricated locations."""
from .store import connect, digest, now, rows

SLOTS = {"commercial": "商场", "residential": "小区", "supplement": "广场"}
CHANNELS = ("flash", "food")


def seed_sampling_plan(slots=("commercial",)):
    if not slots or any(slot not in SLOTS for slot in slots):
        raise ValueError("unsupported_sampling_slot")
    counties = rows("""SELECT a.code,a.name,c.code city_code,c.name city_name
                       FROM areas a JOIN areas c ON c.code=a.parent_code
                       WHERE a.level='district' AND c.level='city' AND c.parent_code='510000'
                       ORDER BY c.code,a.code""")
    created = 0
    with connect() as db:
        for county in counties:
            for slot in slots:
                target = digest("sampling-target", county["city_code"], county["code"], slot)
                query = " ".join((county["city_name"], county["name"], SLOTS[slot]))
                db.execute("""INSERT OR IGNORE INTO sampling_targets
                              (id,city_code,district_code,slot,query_text,created_at) VALUES(?,?,?,?,?,?)""",
                           (target, county["city_code"], county["code"], slot, query, now()))
                created += db.execute("SELECT changes()").fetchone()[0]
                for channel in CHANNELS:
                    run = digest("sampling-run", target, channel)
                    db.execute("""INSERT OR IGNORE INTO sampling_runs
                                  (id,target_id,channel,status,updated_at) VALUES(?,?,?,'planned',?)""",
                               (run, target, channel, now()))
    return {"targets_created": created, "targets": rows("SELECT count(*) n FROM sampling_targets")[0]["n"],
            "channel_runs": rows("SELECT count(*) n FROM sampling_runs")[0]["n"],
            "notice": "仅生成城市/区县搜索任务，没有创建收货地址或采集真实门店。"}


def sampling_plan():
    data = rows("""SELECT t.*,c.name city_name,a.name district_name,
                          r.id run_id,r.channel,r.status,r.location_id,r.reason,l.label location_label,
                          (SELECT count(DISTINCT o.candidate_id) FROM sampling_candidate_observations o
                           WHERE o.target_id=t.id) candidate_count
                   FROM sampling_targets t JOIN sampling_runs r ON r.target_id=t.id
                   JOIN areas c ON c.code=t.city_code JOIN areas a ON a.code=t.district_code
                   LEFT JOIN locations l ON l.id=r.location_id
                   ORDER BY t.city_code,t.district_code,t.slot,r.channel""")
    city_groups: dict[str, dict] = {}
    for item in data:
        group = city_groups.setdefault(item["city_code"], {
            "city_code": item["city_code"], "city_name": item["city_name"], "runs": []})
        group["runs"].append(item)
    return {"province": "四川省", "city_groups": list(city_groups.values()),
            "run_count": len(data), "ready_count": sum(x["status"] == "address_confirmed" for x in data),
            "platform_shop_coverage_percent": None}

