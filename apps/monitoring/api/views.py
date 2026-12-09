from datetime import timedelta

from django.conf import settings
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdministrator, IsAdministratorOrReadOnly
from apps.inventory.selectors import devices_for
from apps.monitoring import selectors, services
from apps.monitoring.models import EventKind, Provider

from .serializers import ConfigSerializer, EventSerializer, RecordSerializer, SimulateSerializer


def visible_device(request, pk):
    """Return the device if the requesting user may see it, or raise 404.

    Returning 404 (rather than 403) means the endpoint does not reveal
    whether a device exists at all to someone who has no access to it.
    """
    return get_object_or_404(devices_for(request.user), pk=pk)


def int_param(request, name, default, low, high):
    try:
        return max(low, min(high, int(request.query_params.get(name, default))))
    except (TypeError, ValueError):
        return default


class ConfigView(APIView):
    permission_classes = [IsAdministratorOrReadOnly]

    @extend_schema(responses=ConfigSerializer)
    def get(self, request, pk):
        config = services.ensure_config(visible_device(request, pk))
        return Response(ConfigSerializer(config).data)

    @extend_schema(request=ConfigSerializer, responses=ConfigSerializer)
    def patch(self, request, pk):
        device = visible_device(request, pk)
        serializer = ConfigSerializer(services.ensure_config(device), data=request.data,
                                      partial=True)
        serializer.is_valid(raise_exception=True)
        config = services.update_config(actor=request.user, device=device,
                                        **serializer.validated_data)
        return Response(ConfigSerializer(config).data)


class RecordListView(ListAPIView):
    serializer_class = RecordSerializer
    filterset_fields = ["outcome", "source"]
    search_fields = []
    ordering_fields = ["checked_at", "response_time_ms"]

    def get_queryset(self):
        queryset = visible_device(self.request, self.kwargs["pk"]).monitoring_records.all()
        hours = self.request.query_params.get("hours")
        if hours:
            since = timezone.now() - timedelta(hours=int_param(self.request, "hours", 24, 1, 720))
            queryset = queryset.filter(checked_at__gte=since)
        return queryset


class EventListView(ListAPIView):
    serializer_class = EventSerializer
    filterset_fields = ["kind"]
    search_fields = []

    def get_queryset(self):
        return visible_device(self.request, self.kwargs["pk"]).monitoring_events.select_related(
            "incident"
        )


class AvailabilityView(APIView):
    """Current period against the previous one, with a daily series."""

    def get(self, request, pk):
        device = visible_device(request, pk)
        config = services.ensure_config(device)
        days = int_param(request, "days", 7, 1, 180)
        source = request.query_params.get("source", config.provider)
        if source not in Provider.values:
            source = config.provider
        start, end = selectors.day_range(days)
        previous_end = start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=days - 1)

        def period(first, last):
            values = selectors.totals([device.pk], source, first, last)
            return {
                "from": first, "to": last, **values.as_dict(),
                "coverage_pct": selectors.coverage_pct(
                    values.checks, config.interval_seconds, first, last
                ),
            }

        outages = device.monitoring_events.filter(
            kind=EventKind.OFFLINE, source=source,
            occurred_at__gte=timezone.now() - timedelta(days=30),
        ).count()
        return Response({
            "source": source,
            "current": period(start, end),
            "previous": period(previous_start, previous_end),
            "series": selectors.daily_series([device.pk], source, days),
            "outages_last_30_days": outages,
            "recurring_problem": outages >= 3,
        })


class SimulateView(APIView):
    permission_classes = [IsAdministrator]

    def initial(self, request, *args, **kwargs):
        if not settings.SIMULATION_CONTROLS_ENABLED:
            raise Http404
        super().initial(request, *args, **kwargs)

    @extend_schema(request=SimulateSerializer)
    def post(self, request, pk):
        device = visible_device(request, pk)
        serializer = SimulateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.set_scenario(actor=request.user, device=device,
                              scenario=serializer.validated_data["scenario"])
        if serializer.validated_data["run_checks"]:
            services.run_checks_now(device, serializer.validated_data["run_checks"])
        device = visible_device(request, pk)
        return Response({"scenario": serializer.validated_data["scenario"],
                         "status": device.effective_status})
