from django.urls import path

from .views import ChartView, SummaryView

urlpatterns = [
    path("dashboard/summary/", SummaryView.as_view(), name="dashboard-summary"),
    path("dashboard/charts/<str:name>/", ChartView.as_view(), name="dashboard-chart"),
]
