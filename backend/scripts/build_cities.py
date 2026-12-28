"""Regenerate planner/data/us_cities.json from GeoNames (CC BY 4.0).

Usage: pip install geonamescache && python scripts/build_cities.py
"""

import json
from pathlib import Path

import geonamescache

OUT = Path(__file__).resolve().parent.parent / "planner/data/us_cities.json"

cities = geonamescache.GeonamesCache(min_city_population=1000).get_cities().values()
rows = sorted(
    (
        [
            c["name"],
            c["admin1code"],
            round(c["latitude"], 4),
            round(c["longitude"], 4),
            c["population"],
            c["timezone"],
        ]
        for c in cities
        if c["countrycode"] == "US"
    ),
    key=lambda row: -row[4],
)
OUT.write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n")
print(f"{len(rows)} cities -> {OUT}")
