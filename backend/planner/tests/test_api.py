import json
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit
from zoneinfo import ZoneInfo

import numpy as np
from django.core.cache import cache
from django.test import SimpleTestCase

from planner.errors import RateLimited, UpstreamError
from planner.providers import routing, weather
from planner.providers.weather import fetch_forecast
from planner.services.places import gazetteer

from .fakes import FakeApis, encode_polyline6

CHICAGO = ZoneInfo("America/Chicago")
TULSA = {"name": "Tulsa, OK", "lat": 36.15, "lon": -95.99}
AMARILLO = {"name": "Amarillo, TX", "lat": 35.22, "lon": -101.83}


@contextmanager
def fake_apis(fake):
    with patch.object(routing, "get_json", fake), patch.object(weather, "get_json", fake):
        yield fake


def tomorrow_8am():
    day = datetime.now(CHICAGO) + timedelta(days=1)
    return day.replace(hour=8, minute=0, second=0, microsecond=0)


class ApiTestCase(SimpleTestCase):
    def setUp(self):
        cache.clear()  # also resets throttling

    def post(self, path, body):
        return self.client.post(path, body, content_type="application/json")

    def plan(self, fake=None, **overrides):
        body = {
            "origin": TULSA,
            "destination": AMARILLO,
            "departure_local": tomorrow_8am().strftime("%Y-%m-%dT%H:%M"),
            "load_lbs": 35000,
            "interval_miles": 25,
        } | overrides
        with fake_apis(fake or FakeApis()):
            return self.post("/api/trips", body)


class TripTests(ApiTestCase):
    def test_returns_three_distinct_routes_with_the_fastest_first_in_calm_weather(self):
        data = self.plan().json()
        self.assertEqual(len(data["routes"]), 3)
        durations = [r["duration_seconds"] for r in data["routes"]]
        self.assertEqual(durations, sorted(durations))
        self.assertEqual(data["recommendation"]["route_id"], data["routes"][0]["id"])
        self.assertEqual(data["notices"], [])

    def test_missing_alternatives_are_filled_with_detours(self):
        fake = FakeApis(alternates=0)
        self.assertEqual(len(self.plan(fake).json()["routes"]), 3)

    def test_departure_is_wall_clock_time_at_the_origin(self):
        expected = tomorrow_8am().astimezone(UTC).isoformat().replace("+00:00", "Z")
        self.assertEqual(self.plan().json()["departure"], expected)

    def test_checkpoints_are_spaced_by_the_interval_and_timed_by_driving(self):
        for interval in (10, 25, 50):
            data = self.plan(interval_miles=interval).json()
            departs = datetime.fromisoformat(data["departure"])
            checkpoints = data["routes"][0]["checkpoints"]
            self.assertEqual([c["mile"] for c in checkpoints[:3]], [0, interval, 2 * interval])
            for c in checkpoints:
                hours = (datetime.fromisoformat(c["eta"]) - departs).total_seconds() / 3600
                self.assertAlmostEqual(hours, c["mile"] / 60, places=2)  # the fake drives 60 mph

    def test_weather_is_read_at_the_arrival_time_not_at_departure(self):
        storm_starts = tomorrow_8am().timestamp() + 3 * 3600

        def conditions(lat, lon, epoch):
            return {"wind_speed_10m": 50 if epoch >= storm_starts else 5}

        checkpoints = self.plan(FakeApis(conditions), load_lbs=0).json()["routes"][0]["checkpoints"]
        self.assertTrue(all(c["risk"] == 0 for c in checkpoints if c["mile"] <= 2 * 60))
        self.assertTrue(all(c["risk"] == 3 for c in checkpoints if c["mile"] >= 3 * 60))

    def test_a_longer_but_safer_route_is_recommended(self):
        def conditions(lat, lon, epoch):  # high wind everywhere except on the northern arc
            on_direct_or_south = -100.5 < lon < -97.5 and lat < 36.1
            return {"wind_speed_10m": 40 if on_direct_or_south else 5}

        data = self.plan(FakeApis(conditions)).json()
        best = data["routes"][0]
        self.assertEqual(best["id"], data["recommendation"]["route_id"])
        self.assertGreater(
            best["duration_seconds"], min(r["duration_seconds"] for r in data["routes"])
        )
        self.assertIn("High miles", data["recommendation"]["reason"])

    def test_load_weight_changes_the_outcome(self):
        def windy(lat, lon, epoch):
            return {"wind_speed_10m": 46}

        light = self.plan(FakeApis(windy), load_lbs=30000).json()
        heavy = self.plan(FakeApis(windy), load_lbs=30001).json()
        self.assertIsNotNone(light["recommendation"]["route_id"])
        self.assertIsNone(heavy["recommendation"]["route_id"])

    def test_summary_miles_add_up(self):
        for route in self.plan().json()["routes"]:
            self.assertAlmostEqual(sum(route["miles_by_risk"]), route["miles"], delta=0.5)

    def test_truck_weight_reaches_the_router(self):
        fake = FakeApis()
        self.plan(fake, load_lbs=40000)
        self.assertIn('"weight":33.1', fake.calls[0][1]["json"])

    def test_rejects_bad_input_with_a_readable_message(self):
        cases = {
            "Departure is in the past.": {"departure_local": "2020-01-01T08:00"},
            "Origin and destination are the same place.": {"destination": TULSA},
            'Interval miles: "30" is not a valid choice.': {"interval_miles": 30},
        }
        for message, override in cases.items():
            response = self.plan(**override)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json(), {"error": message})

    def test_upstream_failure_is_reported(self):
        def broken(*args, **kwargs):
            raise UpstreamError("The routing service is not responding.")

        response = self.plan(broken)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["error"], "The routing service is not responding.")


class HeatmapTests(ApiTestCase):
    def request(self, fake):
        path = [[-95.99, 36.15], [-98.0, 35.5], [-101.83, 35.22]]
        body = {"paths": [path], "departure": tomorrow_8am().isoformat(), "load_lbs": 20000}
        with fake_apis(fake):
            return self.post("/api/heatmap", body)

    def test_covers_every_node_for_49_hours_within_the_quota(self):
        data = self.request(FakeApis()).json()
        self.assertLessEqual(len(data["nodes"]), 180)
        for values in data["scores"].values():
            self.assertEqual(len(values), len(data["nodes"]) * 49)

    def test_hour_axis_starts_at_departure(self):
        start = tomorrow_8am().timestamp()

        def conditions(lat, lon, epoch):
            return {"wind_speed_10m": 25 if epoch == start + 5 * 3600 else 0}

        wind = self.request(FakeApis(conditions)).json()["scores"]["wind"][:49]
        self.assertEqual([hour for hour, value in enumerate(wind) if value], [5])


class ForecastTests(SimpleTestCase):
    def test_wind_is_interpolated_and_precipitation_uses_the_hour_being_driven(self):
        def conditions(lat, lon, epoch):
            hour = epoch // 3600
            return {"wind_speed_10m": 10 * hour, "rain": hour / 10, "showers": 0.01}

        with fake_apis(FakeApis(conditions)):
            forecast = fetch_forecast(np.array([[40.0, -100.0]]), 7200, 12000)
        sample = forecast.at(np.array([0]), np.array([2.5 * 3600]))
        self.assertAlmostEqual(sample.wind_mph[0], 25)
        self.assertAlmostEqual(sample.rain_in_hr[0], 0.31)  # total of 02:00-03:00

    def test_missing_wind_is_an_error_not_a_calm_day(self):
        with (
            fake_apis(FakeApis(lambda *_: {"wind_speed_10m": None})),
            self.assertRaises(UpstreamError),
        ):
            fetch_forecast(np.array([[40.0, -100.0]]), 7200, 12000)


class BrowserWeatherTests(ApiTestCase):
    """When the server's weather quota is used up, the browser fetches the forecast."""

    def test_trip_completes_with_forecasts_fetched_by_the_browser(self):
        fake = FakeApis(lambda *_: {"wind_speed_10m": 40})

        def out_of_quota(service, url, params, **kwargs):
            if url == weather.URL:
                raise RateLimited("Daily limit exceeded")
            return fake(service, url, params, **kwargs)

        refused = self.plan(out_of_quota)
        self.assertEqual(refused.status_code, 503)
        requests = [dict(parse_qsl(urlsplit(url).query)) for url in refused.json()["weather_urls"]]
        answers = [fake("", weather.URL, params, cache_seconds=0) for params in requests]

        completed = self.plan(out_of_quota, weather=answers)
        self.assertEqual(completed.status_code, 200)
        self.assertEqual(completed.json(), self.plan(fake).json())

    def test_forecasts_that_do_not_fit_the_trip_are_rejected(self):
        for bad in ([], [{}], [{"hourly": {v: [0] for v in weather.VARIABLES}}], ["x"], [None]):
            self.assertEqual(self.plan(weather=bad).status_code, 400, bad)


class RoutingProviderTests(SimpleTestCase):
    def test_polyline_round_trip(self):
        points = np.array([[36.15, -95.99], [35.5, -98.123456], [35.22, -101.83]])
        np.testing.assert_allclose(routing.decode_polyline6(encode_polyline6(points)), points)

    def test_long_detours_are_split_into_two_requests(self):
        fake = FakeApis()
        denver, kansas_city, chicago = (39.74, -104.98), (39.10, -94.58), (41.85, -87.65)
        with fake_apis(fake):
            [route] = routing.Valhalla().routes(denver, chicago, 0, via=kansas_city)
        self.assertEqual(len(fake.calls), 2)
        self.assertAlmostEqual(route.track.total_miles, 971, delta=5)
        self.assertAlmostEqual(route.track.total_seconds / 3600, 971 / 60, delta=0.1)
        self.assertTrue((np.diff(route.track.miles) >= 0).all())
        onward = json.loads(fake.calls[1][1]["json"])["locations"][0]
        self.assertAlmostEqual(onward["heading"], 94, delta=2)

    def test_road_names_are_tidied_and_merged(self):
        names = ["I 70 East", "I 70", "US 36 West", "East Colfax Avenue"]
        self.assertEqual(
            [routing.road_name(n) for n in names], ["I-70", "I-70", "US-36", "East Colfax Avenue"]
        )

    def test_osrm_car_speeds_are_capped_to_a_trucks(self):
        shape = encode_polyline6([(40, -100), (40, -99)])
        step = {"geometry": shape, "distance": 85000, "duration": 2400, "ref": "I 80; US 6"}
        route = routing.Osrm._parse({"legs": [{"steps": [step]}], "distance": 85000})
        mph = route.track.total_miles / (route.track.total_seconds / 3600)
        self.assertAlmostEqual(mph, 65, places=1)
        self.assertEqual(route.roads, ("I-80",))


class PlacesTests(ApiTestCase):
    def test_suggestions_match_prefix_and_rank_by_population(self):
        places = self.client.get("/api/places/suggest?q=dallas, t").json()["places"]
        self.assertEqual(places[0]["name"], "Dallas, TX")
        self.assertEqual(places[0]["timezone"], "America/Chicago")
        self.assertEqual(self.client.get("/api/places/suggest?q=").json()["places"], [])

    def test_timezone_of_an_arbitrary_point(self):
        self.assertEqual(gazetteer().timezone_at(39.74, -104.99), "America/Denver")
