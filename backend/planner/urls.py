from django.urls import path

from . import views

urlpatterns = [
    path("health", views.HealthView.as_view()),
    path("places/suggest", views.PlaceSuggestView.as_view()),
    path("places/search", views.PlaceSearchView.as_view()),
    path("trips", views.TripView.as_view()),
    path("heatmap", views.HeatmapView.as_view()),
]
