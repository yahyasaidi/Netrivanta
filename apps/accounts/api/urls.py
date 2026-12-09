from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .views import MeView, MyPasswordView, TechnicianListView, UserViewSet

router = SimpleRouter()
router.register("users", UserViewSet, basename="user")

urlpatterns = [
    path("me/", MeView.as_view(), name="me"),
    path("me/password/", MyPasswordView.as_view(), name="me-password"),
    path("technicians/", TechnicianListView.as_view(), name="technician-list"),
    path("", include(router.urls)),
]
