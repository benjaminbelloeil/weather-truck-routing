"""Street-address search via Nominatim.

Its usage policy forbids autocomplete, so this only runs on an explicit search.
Suggestions while typing come from the bundled city list (services/places.py).
"""

from .http import get_json

URL = "https://nominatim.openstreetmap.org/search"


def search_address(query: str) -> list[dict]:
    results = get_json(
        "The address search",
        URL,
        {"q": query, "format": "jsonv2", "countrycodes": "us", "limit": 5},
        cache_seconds=24 * 3600,
    )
    return [
        {
            "name": row["display_name"].removesuffix(", United States"),
            "lat": float(row["lat"]),
            "lon": float(row["lon"]),
        }
        for row in results
    ]
