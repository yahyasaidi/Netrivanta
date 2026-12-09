from rest_framework.routers import SimpleRouter

from .views import InterventionViewSet, MaintenanceViewSet

router = SimpleRouter()
router.register("maintenance", MaintenanceViewSet, basename="maintenance")
router.register("interventions", InterventionViewSet, basename="intervention")
urlpatterns = router.urls
