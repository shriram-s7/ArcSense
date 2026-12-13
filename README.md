# ArcSense

**Every dangerous curve, found before the crash.**

<p>
  <a href="https://arcsense-nine.vercel.app"><img alt="Live demo" src="https://img.shields.io/badge/Live_demo-arcsense--nine.vercel.app-FF5A4E?style=for-the-badge&logo=vercel&logoColor=white"></a>
  <a href="https://youtu.be/vLx9Y3AByPI"><img alt="Watch the demo on YouTube" src="https://img.shields.io/badge/Watch_demo-YouTube-FF0000?style=for-the-badge&logo=youtube&logoColor=white"></a>
  <a href="https://github.com/shriram-s7/ArcSense"><img alt="GitHub repository" src="https://img.shields.io/badge/Source-GitHub-181717?style=for-the-badge&logo=github&logoColor=white"></a>
</p>

Road Safety Hackathon 2027 (IIT Madras / PanIIT) · Theme: **Safer Speeds on Rural Roads and Highways**

ArcSense screens every highway curve in a district from a desk, with no field survey. It uses open map data only.
For each curve it works out the safe speed, simulates how fast a driver at the speed limit actually arrives, and flags
curves where the gap is dangerous. It then gives the advisory speed for the sign and the low-cost fixes. Road-safety
teams use it to decide which curves to inspect and treat first.

<!-- LINKS:START -->
| Link | URL |
|---|---|
| Live app | https://arcsense-nine.vercel.app |
| Demo video (YouTube) | https://youtu.be/vLx9Y3AByPI |
| Demo video (Google Drive) | https://drive.google.com/file/d/1d46tOUOOLcY47Y-Gny71zDOmMjppNy93/view?usp=sharing |
| Code ZIP (Google Drive) | https://drive.google.com/drive/folders/1ZogMUqWMG-nqsC1BSqZZHeW3PaNoJNPD?usp=sharing |
| GitHub repository | https://github.com/shriram-s7/ArcSense |
| Pitch deck | https://drive.google.com/file/d/1RDSBArTpj94egccyjLZkvpKNWfrgdAuf/view?usp=sharing |
<!-- LINKS:END -->

## The problem

On rural highways, drivers come off long straights at speed into curves built for much less. Finding these curves
today needs field surveys: survey vehicles, trained coders, one stretch at a time. Most rural roads in a state are
never assessed, so dangerous curves go unmarked until crashes reveal them.

**Road users protected:** car, bus, truck and two-wheeler occupants on national highways, state highways and major
district roads, especially at night when the curve is hard to see.

## How it works

| Step | What happens | Method / source |
|---|---|---|
| 1. Road shapes | National highways, state highways and major district roads for one district | OpenStreetMap via Overpass API |
| 2. Terrain | Elevation for road grade and terrain class | AWS Terrain Tiles (SRTM-derived), zoom 12 |
| 3. Curve detection | Heading smoothed along the road; curved stretches with ≥ 6° deflection kept | TxDOT GPS method: smaller curves rarely need signs |
| 4. Radius | Tangent–arc–tangent fit to the map points, with a confidence flag | Standard simple-curve geometry |
| 5. Safe speed | V = √(127·R·(e+f)), f = 0.15, e = 0.07 plain/rolling, 0.10 hill | IRC horizontal curve design |
| 6. Arrival speed | Speed-profile simulation: driver at the legal limit, accelerating at 0.54 m/s² out of each curve | Car limits in MoRTH S.O. 1522(E) 2018; FHWA-RD-99-171 |
| 7. Risk grade | Gap = arrival − safe speed: ≤ 10 good, 10–20 fair, > 20 poor | Lamm design-consistency Criterion I |
| 8. Braking | Distance to slow to safe speed at 3.4 m/s², adjusted for grade | AASHTO design deceleration |
| 9. Fixes | Advisory speed (safe speed rounded down to 5 km/h) and low-cost treatments by grade | Chevrons, warning + advisory plaque, rumble strips, delineators |

All constants live in [`pipeline/config.py`](pipeline/config.py) with their sources.

## What is new

Curve advisory speeds and design-consistency checks are established engineering. Existing methods need someone to
drive each road: GPS and ball-bank surveys in the US, and survey vehicles with manual coding for iRAP star ratings
in India. ArcSense needs **no field data**: it screens a whole district from open data in minutes, using Indian
design standards, and ranks curves for site inspection. It is a triage step before field surveys, not a replacement
for them.

## Results: Dharmapuri district (OSM data 2026-12-13)

| Measure | Value |
|---|---|
| Carriageway km screened | 1149.7 |
| Curves detected | 2797 |
| Radius confidence | 305 high, 210 medium, 2282 low (incl. 146 at junctions) |
| Poor / fair at the legal limit | 77 / 32 |
| Poor / fair at +10 km/h | 107 / 43 |
| Poor / fair at +20 km/h | 148 / 57 |

Most curves are low confidence because OpenStreetMap often maps a bend with only one or two points. ArcSense marks
those **field check** rather than guessing a radius. Curves at road junctions are excluded from the ranking because
they are turning movements, not through-curves.

## Data and components

| Data / component | Source | Cost |
|---|---|---|
| Road geometry (national, state and major district roads) | OpenStreetMap via Overpass API (ODbL) | Free |
| Terrain elevation (road grade, terrain class) | AWS Terrain Tiles, SRTM-derived | Free |
| Curve design constants (e, f) and terrain classes | Indian Roads Congress horizontal curve design | Public standard |
| Speed limits used for the driver model | MoRTH S.O. 1522(E), 2018 (car limits) | Public |
| Risk thresholds | Lamm et al. design-consistency criteria | Published method |
| Analysis pipeline | Python: NumPy, SciPy, Pillow, requests | Open source |
| Web app | deck.gl, MapLibre GL, jsPDF; hosted on Vercel | Free tier |

Output data for Dharmapuri is in `web/data/` (`curves.json`, `roads.json`, `drives.json`, `summary.json`).

## Accuracy (reported honestly)

| Check | Result |
|---|---|
| Radius, synthetic curves (known radius 30–600 m, 1 m map noise) | See `validation/synthetic_results.json`. High-confidence radii: about 3% median error, about 30% at the 90th percentile |
| Radius vs satellite measurement | `validation/radius_compare.py`, results in the app's Method panel |
| GPS ride | `validation/gps_compare.py`, results in the app's Method panel |

**Where it fails or is uncertain**

- Curves with too few map points: radius cannot be measured. These are marked **field check** and get no advisory speed.
- Actual superelevation (banking) is unknown, so the IRC design maximum is assumed.
- Not modelled: traffic volume, rain, road surface, night sight distance, vehicle type (car limits are used).
- Speed limits: the 2018 national car limits are used as the driver's speed. Tamil Nadu limits may differ (the
  notification was quashed for the state by the Madras High Court), so +10 / +20 km/h scenarios are shown.
- OpenStreetMap coverage and geometry quality vary by road.

## Run it

```bash
pip install -r requirements.txt
python -m pipeline.run                 # fetches OSM + terrain, writes web/data/*.json
python validation/synthetic_test.py    # method accuracy test
cd web && python -m http.server 8000   # open http://localhost:8000
```

Change the district in `pipeline/config.py` (`DISTRICT_NAME`). Downloads are cached in `data_raw/`.

## Deploy (Vercel)

The web app is a static site in `web/` (data included), so it needs no build step.

1. Push this repository to GitHub.
2. Go to vercel.com → **Add New → Project** → import the repository.
3. Set **Root Directory** to `web`, **Framework Preset** to `Other`, and leave the build command empty.
4. Deploy, then record the URL: `python tools/set_links.py --live https://<your-app>.vercel.app`

Or, with the Vercel CLI: `cd web && npx vercel --prod`.

## Set links everywhere

```bash
python tools/set_links.py --live <url> --youtube <url> --drive-video <url> --drive-repo <url> --github <url> --deck <url>
```

This updates `web/links.json` (the app footer) and the table at the top of this README.

## Who uses it, cost and pilot

**Users:** State Highways departments, NHAI road-safety cells and road-safety auditors. Run ArcSense per district,
export the ranked list and work orders, verify the top curves on site, then install treatments.

**Rough cost (estimate):**

| Item | Estimate | Basis |
|---|---|---|
| Screening a district with ArcSense | ≈ ₹0 per run | Open data (OpenStreetMap, terrain tiles), runs on a laptop in minutes |
| Site check of a flagged curve | ≈ 1 engineer-day per 8–10 curves | Assumption; confirms radius, banking, sight distance |
| Treatment kit, "poor" curve | ₹40,000–₹80,000 | 6–8 chevrons, 2 warning + advisory signs, ~10 delineator posts, studs and bar markings; Indian market rates of roughly ₹600–1,200 per sq ft for retro-reflective signs and ~₹450 per delineator post, plus installation |
| Treatment kit, "fair" curve | ₹15,000–₹30,000 | Warning + advisory sign, delineators, markings |
| Dharmapuri at the legal limit (77 poor, 32 fair) | ≈ ₹36–72 lakh | Sum of the above; before site checks remove false positives |

**Expected effect:** US federal highway research found that chevrons on rural two-lane curves reduced fatal and
injury crashes by about 16% and night-time crashes by about 25%, and that improved curve delineation had a
benefit-cost ratio above 8:1. Indian results may differ; the pilot below measures them.

**How impact is measured:**
1. Spot speeds at each treated curve before and after (radar gun or GPS), target: arrival speed down to within
   10 km/h of the safe speed (Lamm "good").
2. Crashes, injuries and deaths at treated vs untreated flagged curves over 12–24 months (police / iRAD records),
   using a before-after comparison with control curves.

**Pilot:** one district with the State Highways department: field-check the top 30 flagged curves, treat the top 20,
measure speeds after 1 month and crashes after 12 months.

## Roadmap

| Stage | What | Support needed |
|---|---|---|
| Now | Working PoC on Dharmapuri, live demo, open code | — |
| Next 4 weeks | Field validation: satellite radius checks and GPS speed runs on the top curves; compare ranking with blackspot lists | Access to district blackspot / crash data |
| 3–6 months | District pilot: treat top 20 curves, measure speed change | A highways department partner, treatment budget |
| 6–12 months | Screen every Tamil Nadu district; add truck and two-wheeler speed profiles; banking from mobile surveys | Crash data access (iRAD), state-level adoption |
| Beyond | Any Indian state: the method needs only open map data | National road-safety agency interest |

## Team: The Elite

| Member | Role |
|---|---|
| S Shriram | Lead: built the proof of concept (data pipeline, curve model, web app) and the demo |
| Santhosh K | Field validation: satellite radius checks and GPS speed runs on flagged curves |
| Suresh R | Data and cost: crash and blackspot data requests, treatment cost estimates |
| Sidharthan H | Pilot and outreach: highways department and NHAI road-safety cell engagement |

## Credits

Map data © OpenStreetMap contributors (ODbL). Terrain: AWS Terrain Tiles (Mapzen / SRTM). Libraries: deck.gl,
MapLibre GL, jsPDF, NumPy, SciPy. Basemap © CARTO.
