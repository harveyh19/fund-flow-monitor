# HK car park vacancy: which car parks to show

Source feed: DATA.GOV.HK "Parking Vacancy Data (One-Stop Version)",
`https://api.data.gov.hk/v1/carpark-info-vacancy`. The feed has no "mall"
flag, so `classify_carparks.py` builds `data/carparks.json`:

| Tier | Rule | Evidence stored |
|---|---|---|
| `commercial` | hand-checked list of private / MTR malls (`COMMERCIAL`) | "hand-checked list" |
| `mtr` | park_Id prefix `tdc8p` (MTR group; MTR malls stay `commercial`) | "park_Id in MTR group" |
| `government` | Transport Department car parks (`tdcpN`) and car parks named "Government Offices" / "Municipal Services Building" | the rule matched |
| `estate` | building in the address is a shopping centre / plaza / mall / commercial centre, mostly Link REIT (`tdc14p…`) and Housing Authority | the matched word |

Excluded on purpose: offices and industrial buildings whose names contain
"Plaza", "Place" or "Centre" (`NOT_MALL`), Link "Retail and Car Park" blocks
(small estate retail, not malls), and car parks on streets named "… Place".

Region comes from the `district` field (18 districts → HK Island / Kowloon /
New Territories; Islands counts as NT), because `address.region` is blank for
553 of the 577 car parks.

Not included: sports venues, parks, hospitals and public-housing estate car
parks, though many are government-run.

Rebuild: `python carpark/classify_carparks.py` (live) or
`--info saved.json`. Tests: `python -m pytest carpark`.
