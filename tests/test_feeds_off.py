"""Feeds whose terms do not allow this use are switched off (config.FEEDS_OFF).

Switched off means: no request is sent, stored history is left untouched, old
numbers are not shown as if they were new, and the digest says so plainly.
"""
import gzip
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dashboard_files  # noqa: E402
import digest  # noqa: E402
import test_end_to_end as e2e  # noqa: E402

OFF = {"hkex_southbound": "HKEX's terms forbid access by script",
       "spdr_sector_etfs": "waiting for State Street's permission"}
BLOCKED = ("hkexnews", "hkex.com", "ssga.com")


class Watched(e2e.FakeWeb):
    """Fake web that records every address asked for."""
    asked = []

    def get(self, url, **kw):
        Watched.asked.append(url)
        return super().get(url, **kw)

    def post(self, url, **kw):
        Watched.asked.append(url)
        return super().post(url, **kw)


def _stored(root):
    return {n: gzip.decompress((root / "data" / f"{n}.csv.gz").read_bytes())
            for n in ("southbound", "etf_flows_daily")}


@pytest.fixture
def off_after_on(tmp_path, monkeypatch):
    """One normal run (history is stored), then a run with two feeds off."""
    Watched.asked = []
    e2e._run(tmp_path, monkeypatch, {}, web=Watched)
    for site in ("hkexnews", "ssga.com"):  # control: feeds on really do ask these sites
        assert any(site in u for u in Watched.asked), site
    before = _stored(tmp_path)
    Watched.asked = []
    res, root = e2e._run(tmp_path, monkeypatch, OFF, web=Watched)
    return res, root, before


def test_the_shipped_settings_switch_off_every_restricted_feed():
    from fundflow import config
    assert set(config.FEEDS_OFF) == {"hkex_southbound", "spdr_sector_etfs", "fca_uk_shorts", "finra_short_interest"}
    assert all(str(why).strip() for why in config.FEEDS_OFF.values())


def test_no_request_reaches_a_switched_off_site(off_after_on):
    assert any("fca.org.uk" in u for u in Watched.asked)  # the other feeds did run
    assert [u for u in Watched.asked if any(b in u for b in BLOCKED)] == []


def test_stored_history_is_not_changed(off_after_on):
    _, root, before = off_after_on
    assert _stored(root) == before


def test_old_numbers_are_not_shown_as_new(off_after_on):
    res, root, _ = off_after_on
    assert not [a for a in res["alerts"] if a["feed"] in ("Southbound", "Sector ETF flows")]
    assert res["etf_flows"] == {}
    assert not [k for k in res["hk"] if k.startswith("sb_") or k == "southbound_as_of"]
    for f in ("southbound_buys", "southbound_sells", "southbound_etfs", "lookup_hk_southbound",
              "etf_flows_latest", "etf_flows_series"):
        assert (root / "docs" / f"{f}.csv").read_text().strip() == "", f


def test_hk_short_percent_does_not_use_old_hkex_share_counts(off_after_on):
    res, _, _ = off_after_on
    assert res["hk"]["short_as_of"] == "2026-11-06"      # SFC shorts still collected
    assert res["hk"]["shorts"] and all(r["short_pct"] is None for r in res["hk"]["shorts"])


def test_other_feeds_still_work(off_after_on):
    res, _, _ = off_after_on
    feeds = {a["feed"] for a in res["alerts"]}
    assert {"US short interest", "UK short positions", "13F (hedge funds)"} <= feeds
    assert "signals_errors" not in res["data_status"]


def test_status_and_digest_say_switched_off_not_failed(off_after_on):
    res, root, _ = off_after_on
    st = pd.read_csv(root / "docs" / "data_status.csv").set_index("feed")
    for feed, why in OFF.items():
        assert res["data_status"][feed]["off"] is True and res["data_status"][feed]["ok"] is None
        assert why in st.loc[feed, "note"]
    md = digest.to_markdown(digest.build(root / "docs", None))
    line = next(x for x in md.splitlines() if x.startswith("- Switched off"))
    assert "hkex_southbound" in line and "spdr_sector_etfs" in line and OFF["spdr_sector_etfs"] in line
    assert "Failed this week" not in md
    assert "All feeds downloaded" not in md               # that would be untrue
    assert "All other feeds downloaded." in md
    assert "Mainland investors" not in md
    dashboard_files.build(root / "docs", None, root / "stage")
    rows = {r["feed"]: r for r in json.loads((root / "stage" / "data_status.json").read_text())}
    assert rows["hkex_southbound"]["ok"] == "off" and rows["fca_uk_shorts"]["ok"] == "yes"


def test_recomputing_from_stored_data_also_respects_the_switch(off_after_on, monkeypatch):
    _, root, _ = off_after_on
    from fundflow import run
    sig = json.loads((root / "docs" / "signals.json").read_text())
    sig["data_status"]["hkex_southbound"] = {"ok": True, "as_of": "2026-11-06"}  # as an old file would say
    (root / "docs" / "signals.json").write_text(json.dumps(sig))
    monkeypatch.setattr("sys.argv", ["run", "--only", "signals"])
    run.main()
    res = json.loads((root / "docs" / "signals.json").read_text())
    assert res["data_status"]["hkex_southbound"]["off"] is True
    assert not [a for a in res["alerts"] if a["feed"] == "Southbound"]


def test_holdings_get_no_old_flow_notes(off_after_on):
    import holdings_join
    _, root, _ = off_after_on
    dummy = pd.DataFrame([dict(market="HK", ticker="0009.HK", name="Dummy", shares="1", monitor_link=""),
                          dict(market="LSE-UCITS", ticker="DUMMY", name="Dummy fund", shares="1",
                               monitor_link="XLE flows")])
    rows, hits = holdings_join.join(dummy, root / "docs")
    assert "Southbound" not in rows.loc[0, "summary"]
    assert rows.loc[1, "summary"] == "not covered by the free feeds"
    assert hits.empty


@pytest.mark.parametrize("feed,section,sites", [
    ("finra_short_interest", "us_short", ("finra.org",)), ("fca_uk_shorts", "uk", ("fca.org.uk",)),
    ("cftc_futures", "cftc", ("cftc.gov",)), ("sec_13f", "thirteen_f", ()), ("sfc_hk_shorts", "hk", ("sfc.hk",))])
def test_any_other_feed_can_be_switched_off_the_same_way(tmp_path, monkeypatch, feed, section, sites):
    def asked():
        return [u for u in Watched.asked if any(x in u for x in sites)]
    # empty folder, feed off: a feed with stored history might not have asked anyway
    Watched.asked = []
    e2e._run(tmp_path, monkeypatch, {feed: "test", **OFF}, web=Watched)
    assert asked() == []
    e2e._run(tmp_path, monkeypatch, {}, web=Watched)  # control, and stores history
    assert asked() or not sites
    res, _ = e2e._run(tmp_path, monkeypatch, {feed: "test", **OFF}, web=Watched)
    assert res[section] == {} and res["data_status"][feed]["off"] is True
    assert "signals_errors" not in res["data_status"]


def test_a_misspelt_feed_name_stops_the_run_before_any_download(tmp_path, monkeypatch):
    Watched.asked = []
    with pytest.raises(ValueError, match="unknown feed"):
        e2e._run(tmp_path, monkeypatch, {"hkex_southbuond": "typo"}, web=Watched)
    assert Watched.asked == []


def test_feed_list_matches_what_the_run_really_collects(tmp_path, monkeypatch):
    res, _ = e2e._run(tmp_path, monkeypatch, {})
    from fundflow import run
    assert set(run.FEEDS) == set(res["data_status"])


def test_a_run_with_the_shipped_settings(tmp_path, monkeypatch):
    """The settings as published: only permitted sites are asked, and the digest is honest."""
    from fundflow import config
    shipped = dict(config.FEEDS_OFF)
    e2e._run(tmp_path, monkeypatch, {})  # stores history for every feed
    Watched.asked = []
    res, root = e2e._run(tmp_path, monkeypatch, shipped, web=Watched)
    assert [u for u in Watched.asked if any(b in u for b in BLOCKED + ("finra.org", "fca.org.uk"))] == []
    assert any("cftc.gov" in u for u in Watched.asked)
    assert res["us_short"] == res["uk"] == res["etf_flows"] == {}
    assert {a["feed"] for a in res["alerts"]} == {"13F (hedge funds)"}
    assert "signals_errors" not in res["data_status"]
    for f in ("us_market_si", "us_sector_si", "us_top_si", "lookup_us", "uk_top_shorts", "lookup_uk"):
        assert (root / "docs" / f"{f}.csv").read_text().strip() == "", f
    md = digest.to_markdown(digest.build(root / "docs", None))
    assert all(f in md for f in shipped) and "US short interest (S&P 1500" not in md
    assert "None: the feeds behind it are switched off." in md  # not an empty heading
    assert "This is not an all-clear: 4 feeds are switched off." in md
    dashboard_files.build(root / "docs", None, root / "stage")
    head = json.loads((root / "stage" / "headline.json").read_text())[0]
    assert head["us_avg_short_pct"] is None and head["uk_as_of"] is None
