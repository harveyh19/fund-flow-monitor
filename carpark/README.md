# HK shopping mall car park vacancy: mall classification

Source feed: DATA.GOV.HK "Parking Vacancy Data (One-Stop Version)",
`https://api.data.gov.hk/v1/carpark-info-vacancy`. The feed has no "mall"
flag, so `classify_malls.py` builds `data/malls.json`:

| Tier | Rule | Evidence stored |
|---|---|---|
| `commercial` | hand-checked list of private / MTR malls (`COMMERCIAL`) | "hand-checked list" |
| `estate` | building in the address is a shopping centre / plaza / mall / commercial centre, mostly Link REIT (`tdc14p…`) and Housing Authority | the matched word |

Excluded on purpose: offices and industrial buildings whose names contain
"Plaza", "Place" or "Centre" (`NOT_MALL`), Link "Retail and Car Park" blocks
(small estate retail, not malls), and car parks on streets named "… Place".

Region comes from the `district` field (18 districts → HK Island / Kowloon /
New Territories; Islands counts as NT), because `address.region` is blank for
553 of the 577 car parks.

Rebuild: `python carpark/classify_malls.py` (live) or
`--info saved.json`. Tests: `python -m pytest carpark`.
