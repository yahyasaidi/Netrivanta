from django.urls import path

from .views import AvailabilityView, ConfigView, EventListView, RecordListView, SimulateView

urlpatterns = [
    path("devices/<int:pk>/monitoring/config/", ConfigView.as_view(), name="monitoring-config"),
    path("devices/<int:pk>/monitoring/records/", RecordListView.as_view(), name="monitoring-records"),
    path("devices/<int:pk>/monitoring/events/", EventListView.as_view(), name="monitoring-events"),
    path("devices/<int:pk>/monitoring/availability/", AvailabilityView.as_view(),
         name="monitoring-availability"),
    path("devices/<int:pk>/simulate/", SimulateView.as_view(), name="device-simulate"),
]
