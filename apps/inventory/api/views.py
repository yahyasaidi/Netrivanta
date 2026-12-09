import django_filters
from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.permissions import IsAdministratorOrReadOnly
from apps.inventory import selectors, services
from apps.inventory.models import DeviceCategory, DeviceStatus, NetworkDevice

from .serializers import DeviceSerializer, SiteSerializer, TransferSerializer


class CrudWithoutDelete(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """History must survive, so records are never deleted through the API."""


class SiteViewSet(CrudWithoutDelete):
    permission_classes = [IsAdministratorOrReadOnly]
    serializer_class = SiteSerializer
    filterset_fields = ["status", "responsible_technician"]
    search_fields = ["name", "reference", "address"]
    ordering_fields = ["name", "reference", "device_count", "status"]

    def get_queryset(self):
        return (
            selectors.sites_for(self.request.user)
            .annotate(device_count=Count("devices", filter=Q(devices__is_active=True)))
            .order_by("name", "pk")
        )

    def perform_create(self, serializer):
        serializer.instance = services.save_site(actor=self.request.user, **serializer.validated_data)

    def perform_update(self, serializer):
        services.save_site(actor=self.request.user, site=serializer.instance,
                           **serializer.validated_data)

    @extend_schema(request=TransferSerializer)
    @action(detail=True, methods=["post"], url_path="transfer-devices")
    def transfer_devices(self, request, pk=None):
        serializer = TransferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        moved = services.transfer_devices(
            actor=request.user, source=self.get_object(),
            target=serializer.validated_data["target_site"],
        )
        return Response({"moved": moved})

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        services.archive_site(actor=request.user, site=self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class DeviceFilter(django_filters.FilterSet):
    status = django_filters.ChoiceFilter(field_name="current_status", choices=DeviceStatus.choices)
    category = django_filters.ChoiceFilter(choices=DeviceCategory.choices)
    provider = django_filters.CharFilter(field_name="monitoring__provider")

    class Meta:
        model = NetworkDevice
        fields = ["site", "category", "status", "criticality", "assigned_technician", "is_active"]


class DeviceViewSet(CrudWithoutDelete):
    permission_classes = [IsAdministratorOrReadOnly]
    serializer_class = DeviceSerializer
    filterset_class = DeviceFilter
    search_fields = ["name", "asset_reference", "serial_number", "management_ip",
                     "manufacturer", "model"]
    ordering_fields = ["name", "asset_reference", "category", "site__name", "current_status",
                       "criticality", "last_success_at", "created_at"]

    def get_queryset(self):
        return selectors.devices_for(self.request.user).order_by("name", "pk")

    def _respond(self, device):
        return Response(DeviceSerializer(self.get_queryset().get(pk=device.pk)).data)

    def perform_create(self, serializer):
        serializer.instance = services.save_device(actor=self.request.user,
                                                   **serializer.validated_data)

    def perform_update(self, serializer):
        services.save_device(actor=self.request.user, device=serializer.instance,
                             **serializer.validated_data)

    @extend_schema(request=None, responses=DeviceSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        return self._respond(services.deactivate_device(actor=request.user, device=self.get_object()))

    @extend_schema(request=None, responses=DeviceSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        return self._respond(services.reactivate_device(actor=request.user, device=self.get_object()))

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        """One time-ordered list of everything that happened to a device."""
        device = self.get_object()
        entries = [
            {"at": e.occurred_at, "type": "monitoring", "title": e.get_kind_display(),
             "detail": e.detail, "link": f"/devices/{device.pk}/monitoring/"}
            for e in device.monitoring_events.all()[:50]
        ]
        entries += [
            {"at": i.created_at, "type": "incident", "title": f"{i.reference} {i.title}",
             "detail": i.get_status_display(), "link": f"/incidents/{i.pk}/"}
            for i in device.incidents.all()[:50]
        ]
        entries += [
            {"at": m.completed_at or m.scheduled_for or m.created_at, "type": "maintenance",
             "title": f"{m.reference} {m.get_maintenance_type_display()} maintenance",
             "detail": m.get_status_display(), "link": f"/maintenance/{m.pk}/"}
            for m in device.maintenance_tasks.all()[:50]
        ]
        entries += [
            {"at": i.performed_at, "type": "intervention", "title": i.reference,
             "detail": i.actions_performed[:160], "link": f"/interventions/?device={device.pk}"}
            for i in device.interventions.all()[:50]
        ]
        entries.sort(key=lambda entry: entry["at"], reverse=True)
        return Response(entries[:100])
