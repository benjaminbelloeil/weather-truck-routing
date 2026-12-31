# Weather-Aware Truck Routing

A React + Django app that helps a truck driver choose the safest of three routes, based on the
weather they will meet **at the time they get there**, the weight of their load, and travel time.

**Live app:** https://weather-truck-routing-4x3l.onrender.com · **Walkthrough:** https://www.loom.com/share/ba03fc4ea5e84c8383d5716dce1b41f6

## How it works

1. **Routes.** Valhalla's truck profile returns up to three routes for the truck's gross weight.
   If it finds fewer, the backend asks for routes through a sizeable city away from the ones
   already found, and keeps those that are really different (≤ 85% shared road, ≤ 1.6× the time).
2. **Checkpoints.** Every 10, 25 or 50 miles, plus the destination. Each one's ETA follows the
   speed of the actual roads, not an average.
3. **Weather.** Open-Meteo's hourly forecast is read at each checkpoint's ETA. Wind is
   interpolated between hours; rain and snow use the hour in which the truck passes.
4. **Risk.** The brief's thresholds and load rules, all in
   [`domain/risk.py`](backend/planner/domain/risk.py). A checkpoint's level is its worst condition.
5. **Recommendation.** Fewest Severe miles → fewest High miles → lowest average risk → shortest
   time ([`domain/recommend.py`](backend/planner/domain/recommend.py)). The app says which of these
   decided.
6. **Heatmap.** The backend scores a grid along the corridor for hours 0–48 and sends it once. The
   browser interpolates it in space and time, so the slider needs no further requests.

## Run it locally

Python 3.12+ and Node 22+. No API keys and no database.

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
DJANGO_DEBUG=1 python manage.py runserver
```

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173, proxies /api to Django
```

Tests: `python manage.py test` in `backend`, `npm test` in `frontend`. They use fake providers and
need no network.

## Deploy

One Docker image: Django serves the API and the built React app.

- **Render:** New → Blueprint → select this repository ([`render.yaml`](render.yaml)).
- **Anywhere else:** `docker build -t truck . && docker run -p 8000:8000 truck`, and set
  `DJANGO_ALLOWED_HOSTS=your.domain`.

## Code map

```
backend/planner/
  domain/      Pure rules, no I/O: risk, recommend, checkpoints, geo
  providers/   External APIs: routing (Valhalla, OSRM), weather, geocoding
  services/    Use cases: trip, heatmap, routes (three distinct ones), places
frontend/src/
  components/  Form, route cards, checkpoint table, forecast bar
  map/         TripMap (owns MapLibre), HeatmapOverlay, heatField (heatmap maths)
```

| Endpoint | Purpose |
| --- | --- |
| `POST /api/trips` | Routes with checkpoints, risk and recommendation |
| `POST /api/heatmap` | 49 hours of risk scores on a grid along the given routes |
| `GET /api/places/suggest?q=` | US cities while typing (bundled data) |
| `GET /api/places/search?q=` | Street-address search (Nominatim) |

## Decisions where the brief leaves room

- **No Travel is a veto.** A route with any No Travel checkpoint is never recommended. If all three
  have one, the app says so instead of picking the least bad.
- **Shared band edges** (0.25 in/hr is in two rows) count as the riskier level. Exactly 1.00 in/hr
  of rain and 3.0 of snow are Severe, because the table puts No Travel strictly above them.
- **"Wind" is sustained wind.** Gusts are shown but do not change the level.
- **Severe and High miles.** A checkpoint stands for the road halfway to each neighbour, so the
  miles per level always add up to the route.
- **Average risk** is the mile-weighted mean of the levels, from 0 (Low) to 4 (No Travel).
- **Slider hour 0 is the departure**, so the heatmap lines up with the truck marker.
- **Departure is in the origin's time zone;** each ETA is in the checkpoint's own.

## Limits

- ETAs are driving time only. Hours-of-service breaks are not modelled.
- Valhalla's public server accepts trips up to about 930 miles in a straight line. Longer ones fall
  back to OSRM's car network at truck speeds, and the app says so.
- Departure can be at most 12 days ahead, and trips are capped at 550 checkpoints (about 1,800 miles
  at 10-mile spacing), because of the free weather API.
- Open-Meteo's free quota is per IP address, and on shared hosting other sites can use it up. The
  server then returns the forecast requests it needs, the visitor's browser makes them on its own
  quota, and the server continues as usual (`WeatherNeeded` in `errors.py`).

## Data sources

Routing: [Valhalla](https://valhalla.github.io/valhalla/) (FOSSGIS) and [OSRM](https://project-osrm.org/) ·
Weather: [Open-Meteo](https://open-meteo.com/) · Map and addresses: © [OpenStreetMap](https://www.openstreetmap.org/copyright)
contributors · Cities: [GeoNames](https://www.geonames.org/) (CC BY 4.0)
