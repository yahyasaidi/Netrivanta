import django_filters
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.incidents.selectors import incidents_for
from apps.inventory.api.views import CrudWithoutDelete
from apps.inventory.selectors import devices_for
from apps.maintenance import selectors, services
from apps.maintenance.models import Intervention, Maintenance, MaintenanceStatus

from .serializers import (
    InterventionSerializer,
    MaintenanceSerializer,
    MaintenanceTransitionSerializer,
)


class MaintenanceFilter(django_filters.FilterSet):
    view = django_filters.ChoiceFilter(
        method="filter_view",
        choices=[("upcoming", "Upcoming"), ("overdue", "Overdue"), ("completed", "Completed")],
    )

    class Meta:
        model = Maintenance
        fields = ["status", "maintenance_type", "device", "site", "assigned_to"]

    def filter_view(self, queryset, name, value):
        if value == "upcoming":
            return selectors.upcoming(queryset)
        if value == "overdue":
            return selectors.overdue(queryset)
        return queryset.filter(status=MaintenanceStatus.COMPLETED)


class MaintenanceViewSet(CrudWithoutDelete):
    serializer_class = MaintenanceSerializer
    filterset_class = MaintenanceFilter
    search_fields = ["reference", "description", "device__name", "device__asset_reference"]
    ordering_fields = ["scheduled_for", "created_at", "status", "reference", "completed_at"]

    def get_queryset(self):
        return selectors.maintenance_for(self.request.user).order_by("-scheduled_for", "-pk")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        device = get_object_or_404(devices_for(request.user), pk=data.pop("device").pk)
        task = services.create_maintenance(actor=request.user, device=device, **data)
        return Response(self.get_serializer(task).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        task = self.get_object()
        serializer = self.get_serializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        data.pop("device", None)
        task = services.update_maintenance(actor=request.user, task=task, **data)
        return Response(self.get_serializer(task).data)

    @extend_schema(request=MaintenanceTransitionSerializer, responses=MaintenanceSerializer)
    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        serializer = MaintenanceTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = services.transition_maintenance(actor=request.user, task=self.get_object(),
                                               **serializer.validated_data)
        return Response(self.get_serializer(task).data)


class InterventionViewSet(CrudWithoutDelete):
    serializer_class = InterventionSerializer
    filterset_fields = ["device", "incident", "maintenance", "technician", "outcome"]
    search_fields = ["reference", "problem", "actions_performed", "device__name"]
    ordering_fields = ["performed_at", "reference"]

    def get_queryset(self):
        return selectors.interventions_for(self.request.user)

    def _check_scope(self, data):
        """Linked records must be visible to the person linking them."""
        user = self.request.user
        checks = [
            ("device", devices_for(user)),
            ("incident", incidents_for(user)),
            ("maintenance", selectors.maintenance_for(user)),
        ]
        for name, visible in checks:
            if data.get(name) is not None and not visible.filter(pk=data[name].pk).exists():
                raise ValidationError({name: "That record is not available to you."})

    def perform_create(self, serializer):
        self._check_scope(serializer.validated_data)
        serializer.instance = services.save_intervention(
            actor=self.request.user, **serializer.validated_data
        )

    def perform_update(self, serializer):
        data = dict(serializer.validated_data)
        data.pop("device", None)
        self._check_scope(data)
        serializer.instance = services.save_intervention(
            actor=self.request.user, intervention=Intervention.objects.get(pk=serializer.instance.pk),
            **data,
        )
