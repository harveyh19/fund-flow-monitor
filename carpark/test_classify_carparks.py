"""Offline tests for carpark/classify_carparks.py (no network)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import classify_carparks as cm  # noqa: E402

DATA = Path(__file__).parent / "data" / "carparks.json"


def cp(pid, name, district, display=""):
    return {"park_Id": pid, "name": name, "district": district,
            "displayAddress": display, "latitude": 22.3, "longitude": 114.2}


def test_region_mapping_covers_18_districts_and_suffix():
    assert len(cm.REGION_BY_DISTRICT) == 18
    assert cm.region_for("Kwun Tong District") == "kowloon"
    assert cm.region_for("Islands") == "new-territories"
    assert cm.region_for("Wan Chai") == "hk-island"
    assert cm.region_for("Atlantis") is None
    assert cm.region_for(None) is None


def test_street_named_place_is_not_a_mall():
    # Regression: "1 Edinburgh Place" matched \bplace\b before the fix.
    # (Non-TD id: real City Hall, tdcp5, is kept as a government car park.)
    malls, _ = cm.classify([cp("x1", "Some Car Park",
                               "Central & Western",
                               "1 Edinburgh Place, Central, Hong Kong")])
    assert malls == []


def test_estate_shopping_centre_included_with_evidence():
    malls, _ = cm.classify([cp("tdc14p4332", "Lok Fu UNY Car Park",
                               "Wong Tai Sin",
                               "Lok Fu Place, 198 Junction Road, Wang Tau Hom")])
    assert len(malls) == 1
    m = malls[0]
    assert (m["tier"], m["region"]) == ("estate", "kowloon")
    assert "Place" in m["evidence"]


def test_retail_and_car_park_block_excluded():
    malls, _ = cm.classify([cp("tdc14p1007", "Tong Ming Car Park", "Sai Kung",
                               "Tong Ming Court Retail and Car Park, 15 Tong Ming Street")])
    assert malls == []


def test_not_mall_override_beats_pattern():
    malls, _ = cm.classify([cp("37", "Manhattan Place Carpark",
                               "Kwun Tong District", "Manhattan Place, 23 Wang Tai Road")])
    assert malls == []


def test_commercial_list_and_missing_id_reported():
    malls, problems = cm.classify([cp("tdc332p1", "apm Car Park", "Kwun Tong",
                                      "418 Kwun Tong Road")])
    assert malls[0]["tier"] == "commercial" and malls[0]["mall"] == "apm"
    # Every other COMMERCIAL id is absent from this one-item feed.
    assert len(problems) == len(cm.COMMERCIAL) - 1


def test_override_lists_do_not_overlap():
    assert not set(cm.COMMERCIAL) & cm.NOT_MALL


def test_committed_output_is_well_formed():
    malls = json.loads(DATA.read_text(encoding="utf-8"))
    ids = [m["park_Id"] for m in malls]
    assert len(ids) == len(set(ids))
    assert {m["region"] for m in malls} == {"hk-island", "kowloon", "new-territories"}
    assert {m["tier"] for m in malls} == {"commercial", "estate", "mtr", "government"}
    assert set(cm.COMMERCIAL) <= set(ids)
    assert not set(ids) & cm.NOT_MALL


def test_mtr_station_and_mtr_mall_tiers():
    malls, _ = cm.classify([
        cp("tdc8p1", "MTR Tsing Yi Station Car Park", "Kwai Tsing"),
        cp("tdc8p10", "ELEMENTS Carpark", "Yau Tsim Mong"),
    ])
    tiers = {m["park_Id"]: m["tier"] for m in malls}
    assert tiers == {"tdc8p1": "mtr", "tdc8p10": "commercial"}


def test_government_by_td_id_and_by_name():
    malls, _ = cm.classify([
        cp("tdcp5", "City Hall Car Park", "Central & Western",
           "1 Edinburgh Place, Central, Hong Kong"),
        cp("tdc10p2", "Shatin Government Offices", "Sha Tin"),
        cp("tdc58p2", "Lei Yue Mun Municipal Services Building", "Kwun Tong"),
        cp("tdc8p99x", "Not an id pattern", "Sha Tin"),
        cp("tdcp", "No number", "Sha Tin"),
    ])
    assert {m["park_Id"]: m["tier"] for m in malls} == {
        "tdcp5": "government", "tdc10p2": "government", "tdc58p2": "government"}
