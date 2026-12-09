from django.urls import path

from .views import page

# name, path, title, script, navigation key, roles allowed (None = everyone signed in)
ADMIN = ("administrator",)
PAGES = [
    ("dashboard", "", "Dashboard", "dashboard", "dashboard", None),
    ("devices", "devices/", "Device inventory", "devices", "devices", None),
    ("device-detail", "devices/<int:pk>/", "Device", "device-detail", "devices", None),
    ("device-monitoring", "devices/<int:pk>/monitoring/", "Device monitoring",
     "device-monitoring", "monitoring", None),
    ("monitoring", "monitoring/", "Monitoring", "monitoring", "monitoring", None),
    ("sites", "sites/", "Sites", "sites", "sites", None),
    ("site-detail", "sites/<int:pk>/", "Site", "site-detail", "sites", None),
    ("incidents", "incidents/", "Incidents", "incidents", "incidents", None),
    ("incident-detail", "incidents/<int:pk>/", "Incident", "incident-detail", "incidents", None),
    ("maintenance", "maintenance/", "Maintenance", "maintenance", "maintenance", None),
    ("maintenance-detail", "maintenance/<int:pk>/", "Maintenance task",
     "maintenance-detail", "maintenance", None),
    ("interventions", "interventions/", "Interventions", "interventions", "interventions", None),
    ("notifications", "notifications/", "Notifications", "notifications", "notifications", None),
    ("reports", "reports/", "Reports", "reports", "reports", None),
    ("users", "users/", "User management", "users", "users", ADMIN),
    ("activity", "activity/", "Activity log", "activity", "activity", ADMIN),
    ("profile", "profile/", "Profile and settings", "profile", "profile", None),
]

urlpatterns = [
    path(route, page, {"title": title, "script": script, "nav": nav, "roles": roles}, name=name)
    for name, route, title, script, nav, roles in PAGES
]
