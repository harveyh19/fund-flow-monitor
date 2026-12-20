"""Build carpark/data/carparks.json: which car parks in the HK government's
"Parking Vacancy Data (One-Stop Version)" feed to show (shopping malls,
MTR car parks and government car parks), and which region
(HK Island / Kowloon / New Territories) each is in.

The feed has no "mall" flag (carpark_Type and nature are empty for ~96% of
entries), so classification is:

  1. COMMERCIAL: a hand-checked list of park_Ids for private / MTR malls.
  2. MTR: park_Id prefix "tdc8p" (the feed's MTR group: station car
     parks and MTR malls such as ELEMENTS and Maritime Square).
  3. GOVERNMENT: Transport Department public car parks (park_Id "tdcpN")
     and car parks in Government Offices / Municipal Services Buildings.
  4. ESTATE: car parks whose address names a shopping centre in or next to
     a public housing estate (mostly Link REIT, park_Id prefix "tdc14p",
     plus Housing Authority centres). Matched by a pattern on the building
     name in the address, minus a hand-checked exclusion list.

Every included car park records the rule that included it ("evidence").

Usage:
    python carpark/classify_carparks.py                 # fetch live feed
    python carpark/classify_carparks.py --info FILE     # use a saved copy
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

INFO_URL = ("https://api.data.gov.hk/v1/carpark-info-vacancy"
            "?data=info&vehicleTypes=privateCar&lang=en_US")
OUT = Path(__file__).parent / "data" / "carparks.json"

# 18 District Council districts -> 3 regions (Islands counted as NT).
REGION_BY_DISTRICT = {
    "Central & Western": "hk-island", "Wan Chai": "hk-island",
    "Eastern": "hk-island", "Southern": "hk-island",
    "Yau Tsim Mong": "kowloon", "Sham Shui Po": "kowloon",
    "Kowloon City": "kowloon", "Wong Tai Sin": "kowloon",
    "Kwun Tong": "kowloon",
    "Kwai Tsing": "new-territories", "Tsuen Wan": "new-territories",
    "Tuen Mun": "new-territories", "Yuen Long": "new-territories",
    "North": "new-territories", "Tai Po": "new-territories",
    "Sha Tin": "new-territories", "Sai Kung": "new-territories",
    "Islands": "new-territories",
}

# Private-developer / MTR shopping malls, checked by hand against the feed's
# name and address. park_Id -> mall name to display.
COMMERCIAL = {
    # HK Island
    "tdc1p1": "Lee Garden One", "tdc1p2": "Lee Garden Two",
    "tdc1p5": "Lee Garden Three", "tdc1p4": "Hysan Place",
    "tdc8p9": "Paradise Mall", "tdc328p1": "Harbour North",
    "tdc21p1": "The Peak Galleria",
    # Kowloon
    "tdc8p10": "ELEMENTS", "tdc368p1": "MOKO", "tdc332p1": "apm",
    "30": "Telford Plaza", "31": "Telford Plaza", "32": "Telford Plaza",
    "104": "AIRSIDE", "tdc121p1": "AIRSIDE", "tdc316p1": "Mikiki",
    "tdc412p1": "D2 Place", "tdc413p1": "D2 Place",
    "tdc317p1": "V Walk",
    # New Territories
    "tdc279p1": "New Town Plaza", "tdc280p1": "New Town Plaza",
    "tdc16p575": "Hilton Plaza", "tdc306p1": "HomeSquare",
    "tdc312p1": "Metroplaza", "tdc327p1": "Tsuen Wan Plaza",
    "tdc403p1": "Nina Mall 2", "tdc404p1": "D·PARK",
    "tdc5p4": "Panda Place",
    "tdc8p7": "Maritime Square", "tdc8p12": "Maritime Square 2",
    "tdc25p43": "Tuen Mun Town Plaza Phase 2",
    "tdc330p1": "V city", "tdc331p1": "V city",
    "tdc320p1": "YOHO MALL I", "tdc321p1": "YOHO MALL II",
    "tdc325p1": "Landmark North", "tdc319p1": "Uptown Plaza",
    "tdc304p1": "Tai Po Mega Mall",
    "tdc8p8": "PopCorn", "tdc8p16": "The LOHAS",
    "tdc311p1": "Ocean PopWalk", "tdc343p1": "East Point City",
    "tdc322p1": "Park Central",
    "tdc49p1": "Citygate", "tdc49p2": "Citygate", "tdc49p4": "Citygate",
}

# MTR malls in COMMERCIAL keep tier "commercial"; other tdc8p ids are "mtr".
MTR_ID = re.compile(r"^tdc8p\d+$")
# Transport Department public car parks (e.g. City Hall, Rumsey Street).
TD_ID = re.compile(r"^tdcp\d+$")
GOVERNMENT_NAME = re.compile(r"government offices|municipal services building", re.I)

# A shopping centre named as the building in the address (or in the name).
ESTATE_PATTERN = re.compile(
    r"shopping centre|shopping circuit|commercial centre|commercial complex|"
    r"\bplaza\b|\bmall\b|\bplace\b|tko spot|tko gateway|t town|^domain\b",
    re.I,
)

# Matched ESTATE_PATTERN but are not shopping malls (offices, industrial
# buildings), or are covered by COMMERCIAL. Checked by hand.
NOT_MALL = {
    "37",          # Manhattan Place: office tower
    "tdc50p8",     # Prosperity Place: office
    "tdc25p37",    # Sunshine Plaza (Hung Hom): office / commercial
    "tdc25p36",    # Technology Plaza: industrial
    "tdc265p1",    # Laws Commercial Plaza: industrial / commercial
    "tdc46p1",     # Papillons Square: not confirmed as a mall
    "tdc6p17",     # Hung Fuk Estate: address is only the centre's office
}


def region_for(district: str | None) -> str | None:
    if not district:
        return None
    name = re.sub(r"\s+District$", "", district.strip())
    return REGION_BY_DISTRICT.get(name)


def address_building(cp: dict) -> str:
    """The building part of the address.

    Uses address.buildingName when given; otherwise the comma-separated
    parts of displayAddress that do not start with a street number, so that
    streets such as "1 Edinburgh Place" are not read as a mall named "Place".
    """
    addr = cp.get("address") or {}
    if addr.get("buildingName"):
        return addr["buildingName"]
    parts = [p.strip() for p in (cp.get("displayAddress") or "").split(",")]
    return ", ".join(p for p in parts if p and not p[0].isdigit())


def classify(carparks: list[dict]) -> tuple[list[dict], list[str]]:
    """Return (malls, problems). problems lists ids that could not be placed."""
    by_id = {cp["park_Id"]: cp for cp in carparks}
    malls, problems = [], []

    for pid in COMMERCIAL:
        if pid not in by_id:
            problems.append(f"{pid}: in COMMERCIAL but not in feed")

    for cp in carparks:
        pid = cp["park_Id"]
        if pid in COMMERCIAL:
            tier, evidence, mall = "commercial", "hand-checked list", COMMERCIAL[pid]
        elif pid in NOT_MALL:
            continue
        elif MTR_ID.match(pid):
            tier, evidence, mall = "mtr", "park_Id in MTR group (tdc8p)", None
        elif TD_ID.match(pid):
            tier, evidence, mall = ("government",
                                    "park_Id is a Transport Department car park (tdcp)",
                                    None)
        elif m := GOVERNMENT_NAME.search(cp.get("name", "")):
            tier, evidence, mall = "government", f"name matches '{m.group(0)}'", None
        else:
            text = f"{cp.get('name', '')} | {address_building(cp)}"
            m = ESTATE_PATTERN.search(text)
            if not m:
                continue
            tier, evidence = "estate", f"address/name matches '{m.group(0)}'"
            mall = None
        region = region_for(cp.get("district"))
        if region is None:
            problems.append(f"{pid}: unknown district {cp.get('district')!r}")
            continue
        malls.append({
            "park_Id": pid,
            "carpark": cp.get("name"),
            "mall": mall,
            "tier": tier,
            "region": region,
            "district": re.sub(r"\s+District$", "", cp.get("district", "")),
            "lat": cp.get("latitude"),
            "lon": cp.get("longitude"),
            "evidence": evidence,
        })
    malls.sort(key=lambda m: (m["region"], m["tier"], m["district"], m["carpark"]))
    return malls, problems


def load(path: str | None) -> list[dict]:
    if path:
        raw = Path(path).read_text(encoding="utf-8")
    else:
        import requests
        raw = requests.get(INFO_URL, timeout=60).text
    raw = raw.lstrip("\ufeff")
    return json.loads(raw)["results"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--info", help="saved JSON from the info endpoint")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args(argv)

    carparks = load(args.info)
    malls, problems = classify(carparks)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(malls, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    counts = {}
    for m in malls:
        counts[(m["region"], m["tier"])] = counts.get((m["region"], m["tier"]), 0) + 1
    print(f"{len(malls)} car parks kept of {len(carparks)} -> {out}")
    for k in sorted(counts):
        print(f"  {k[0]:16} {k[1]:10} {counts[k]}")
    for p in problems:
        print("PROBLEM:", p, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
