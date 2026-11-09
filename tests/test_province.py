from beer_system.province import province_plan
from beer_system.store import add_location, connect, rows


def test_scope_is_all_sichuan_both_channels_without_fabricated_coverage():
    report = province_plan()
    assert (report["cities"], report["counties"], report["channel_county_combinations"]) == (21, 183, 366)
    assert report["platform_coverage_percent"] is None
    assert all(set(c["channels"]) == {"flash", "food"} for c in report["data"])
    assert not rows("SELECT * FROM jobs")


def test_registered_or_synthetic_address_cannot_qualify_live_sampling():
    add_location("synthetic", district_code="510104", origin="synthetic", status="verified")
    candidate = add_location("manual", district_code="510104", origin="manual", status="verified")
    district = next(a for a in province_plan()["data"] if a["code"] == "510104")
    assert [p["id"] for p in district["candidate_locations"]] == [candidate]
    assert all(s["status"] == "awaiting_location_ui_evidence" and not s["auto_queued"]
               for s in district["channels"].values())


def test_foreign_district_does_not_enter_sichuan_plan():
    with connect() as db:
        db.execute("INSERT INTO areas VALUES('110000','北京',NULL,'province')")
        db.execute("INSERT INTO areas VALUES('110100','北京市','110000','city')")
        db.execute("INSERT INTO areas VALUES('110101','东城','110100','district')")
    assert province_plan()["counties"] == 183

