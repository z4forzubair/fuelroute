from django.urls import path

from . import views

urlpatterns = [
    path("api/route/", views.route_plan, name="route-plan"),
    path("api/route/map/", views.route_map, name="route-map"),
]
