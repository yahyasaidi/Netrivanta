import django_filters
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.incidents import services
from apps.incidents.models import ACTIVE_INCIDENT, Incident
from apps.incidents.selectors import incidents_for
from apps.inventory.selectors import devices_for

from .serializers import (
    AssignSerializer,
    IncidentDetailSerializer,
    IncidentSerializer,
    NoteSerializer,
    TransitionSerializer,
)


class IncidentFilter(django_filters.FilterSet):
    active = django_filters.BooleanFilter(method="filter_active")

    class Meta:
        model = Incident
        fields = ["status", "severity", "priority", "site", "device", "assigned_to", "source"]

    def filter_active(self, queryset, name, value):
        if value:
            return queryset.filter(status__in=ACTIVE_INCIDENT)
        return queryset.exclude(status__in=ACTIVE_INCIDENT)


class IncidentViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    filterset_class = IncidentFilter
    search_fields = ["reference", "title", "description", "device__name", "device__asset_reference"]
    ordering_fields = ["created_at", "updated_at", "severity", "status", "reference"]

    def get_queryset(self):
        return incidents_for(self.request.user)

    def get_serializer_class(self):
        if self.action in ("retrieve", "partial_update", "update"):
            return IncidentDetailSerializer
        return IncidentSerializer

    def _detail(self, pk, code=status.HTTP_200_OK):
        incident = self.get_queryset().prefetch_related("notes__author").get(pk=pk)
        serializer = IncidentDetailSerializer(incident, context=self.get_serializer_context())
        return Response(serializer.data, status=code)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        # A technician can only report a problem on a device they can see.
        device = get_object_or_404(devices_for(request.user), pk=data.pop("device").pk,
                                   is_active=True)
        incident = services.create_incident(actor=request.user, device=device, **data)
        return self._detail(incident.pk, status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        incident = self.get_object()
        serializer = self.get_serializer(incident, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        data.pop("device", None)  # the affected device is fixed at creation
        services.update_incident(actor=request.user, incident=incident, **data)
        return self._detail(incident.pk)

    @extend_schema(request=AssignSerializer, responses=IncidentDetailSerializer)
    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        serializer = AssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        incident = self.get_object()
        services.assign_incident(actor=request.user, incident=incident,
                                 technician=serializer.validated_data["technician"])
        return self._detail(incident.pk)

    @extend_schema(request=TransitionSerializer, responses=IncidentDetailSerializer)
    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        serializer = TransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        incident = self.get_object()
        services.transition_incident(actor=request.user, incident=incident,
                                     **serializer.validated_data)
        return self._detail(incident.pk)

    @extend_schema(request=NoteSerializer, responses=NoteSerializer)
    @action(detail=True, methods=["post"])
    def notes(self, request, pk=None):
        serializer = NoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        note = services.add_note(actor=request.user, incident=self.get_object(),
                                 body=serializer.validated_data["body"])
        return Response(NoteSerializer(note).data, status=status.HTTP_201_CREATED)
