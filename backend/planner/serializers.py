from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
from rest_framework import serializers

from .domain.geo import haversine_miles
from .services.places import gazetteer

MAX_LOAD_LBS = 80_000
# The forecast reaches 16 days; leave room for the drive and the heatmap's 48 hours.
MAX_DAYS_AHEAD = 12


class PlaceSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=300)
    lat = serializers.FloatField(min_value=15, max_value=75)
    lon = serializers.FloatField(min_value=-180, max_value=-60)


class WeatherSerializer(serializers.Serializer):
    """Forecasts fetched by the browser, sent only after a `WeatherNeeded` response."""

    weather = serializers.ListField(child=serializers.JSONField(), required=False, max_length=10)


class TripRequestSerializer(WeatherSerializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    # Wall-clock time at the origin, "YYYY-MM-DDTHH:MM", as a driver would say it.
    departure_local = serializers.RegexField(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
    load_lbs = serializers.FloatField(min_value=0, max_value=MAX_LOAD_LBS)
    interval_miles = serializers.ChoiceField(choices=[10, 25, 50])

    def validate(self, data):
        origin, destination = data["origin"], data["destination"]
        ends = np.array([[origin["lat"], origin["lon"]], [destination["lat"], destination["lon"]]])
        if haversine_miles(ends[0], ends[1]) < 1:
            raise serializers.ValidationError("Origin and destination are the same place.")

        try:
            naive = datetime.fromisoformat(data.pop("departure_local"))
        except ValueError as exc:
            raise serializers.ValidationError("Departure is not a valid date.") from exc
        zone = ZoneInfo(gazetteer().timezone_at(origin["lat"], origin["lon"]))
        departure = naive.replace(tzinfo=zone).astimezone(UTC)
        now = datetime.now(UTC)
        if departure < now - timedelta(hours=1):
            raise serializers.ValidationError("Departure is in the past.")
        if departure > now + timedelta(days=MAX_DAYS_AHEAD):
            raise serializers.ValidationError(
                f"Departure must be within {MAX_DAYS_AHEAD} days, the reach of the forecast."
            )
        data["departure"] = departure
        return data


class PathField(serializers.ListField):
    """A [[lon, lat], ...] line, converted to a (n, 2) lat/lon array."""

    child = serializers.ListField(
        child=serializers.FloatField(min_value=-180, max_value=180), min_length=2, max_length=2
    )

    def to_internal_value(self, data):
        return np.array(super().to_internal_value(data))[:, ::-1]


class HeatmapRequestSerializer(WeatherSerializer):
    paths = serializers.ListField(
        child=PathField(min_length=2, max_length=1500), min_length=1, max_length=3
    )
    departure = serializers.DateTimeField()
    load_lbs = serializers.FloatField(min_value=0, max_value=MAX_LOAD_LBS)

    def validate_departure(self, departure):
        now = datetime.now(UTC)
        if not now - timedelta(days=1) <= departure <= now + timedelta(days=MAX_DAYS_AHEAD + 1):
            raise serializers.ValidationError("Outside the forecast range.")
        return departure
