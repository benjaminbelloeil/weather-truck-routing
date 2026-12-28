from rest_framework.response import Response
from rest_framework.views import APIView

from .providers.geocoding import search_address
from .serializers import HeatmapRequestSerializer, TripRequestSerializer
from .services.heatmap import build_heatmap
from .services.places import gazetteer
from .services.trip import plan_trip


class HealthView(APIView):
    def get(self, request):
        return Response({"status": "ok"})


class PlaceSuggestView(APIView):
    """City suggestions while typing. Local data, so it is instant and unlimited."""

    def get(self, request):
        return Response({"places": gazetteer().suggest(request.query_params.get("q", "")[:100])})


class PlaceSearchView(APIView):
    """Full street-address search, on explicit request only."""

    throttle_scope = "search"

    def get(self, request):
        query = request.query_params.get("q", "").strip()[:200]
        places = search_address(query) if len(query) >= 3 else []
        for place in places:
            place["timezone"] = gazetteer().timezone_at(place["lat"], place["lon"])
        return Response({"places": places})


class TripView(APIView):
    throttle_scope = "plan"

    def post(self, request):
        serializer = TripRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(plan_trip(**serializer.validated_data))


class HeatmapView(APIView):
    throttle_scope = "plan"

    def post(self, request):
        serializer = HeatmapRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(build_heatmap(**serializer.validated_data))
