from django.contrib.auth import views as auth_views
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

from apps.accounts.permissions import IsAdministrator
from apps.core.views import health

api_patterns = [
    path("", include("apps.accounts.api.urls")),
    path("", include("apps.inventory.api.urls")),
    path("", include("apps.monitoring.api.urls")),
    path("", include("apps.incidents.api.urls")),
    path("", include("apps.maintenance.api.urls")),
    path("", include("apps.notifications.api.urls")),
    path("", include("apps.reports.api.urls")),
    path("", include("apps.dashboard.api.urls")),
    path("", include("apps.core.api.urls")),
    path("schema/", SpectacularAPIView.as_view(permission_classes=[IsAdministrator]), name="schema"),
]

urlpatterns = [
    path("health/", health, name="health"),
    path("login/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password-reset/", auth_views.PasswordResetView.as_view(), name="password_reset"),
    path("password-reset/sent/", auth_views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path("reset/done/", auth_views.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
    path("api/v1/", include(api_patterns)),
    path("", include("apps.dashboard.urls")),
]
