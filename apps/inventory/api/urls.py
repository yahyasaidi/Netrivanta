from rest_framework.routers import SimpleRouter

from .views import DeviceViewSet, SiteViewSet

router = SimpleRouter()
router.register("sites", SiteViewSet, basename="site")
router.register("devices", DeviceViewSet, basename="device")
urlpatterns = router.urls
