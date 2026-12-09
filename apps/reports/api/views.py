from datetime import timedelta

from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.activity import log_activity
from apps.monitoring.models import Provider
from apps.reports.builders import REPORTS, SOURCE_REPORTS, Filters
from apps.reports.exports import csv_response

MAX_SCREEN_ROWS = 1000


class FilterSerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    site = serializers.IntegerField(required=False, min_value=1)
    category = serializers.CharField(required=False, allow_blank=True)
    status = serializers.CharField(required=False, allow_blank=True)
    source = serializers.ChoiceField(choices=Provider.choices, required=False)

    def validate(self, attrs):
        attrs.setdefault("date_to", timezone.localdate())
        attrs.setdefault("date_from", attrs["date_to"] - timedelta(days=29))
        if attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError({"date_from": "Start date is after the end date."})
        if (attrs["date_to"] - attrs["date_from"]).days > 366:
            raise serializers.ValidationError({"date_from": "Choose a period of at most a year."})
        return attrs


class ReportView(APIView):
    @extend_schema(parameters=[FilterSerializer,
                               OpenApiParameter("export", str, enum=["csv"])])
    def get(self, request, report_type):
        if report_type not in REPORTS:
            raise Http404
        data = {k: v for k, v in request.query_params.items() if v != "" and k != "export"}
        serializer = FilterSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        filters = Filters(**serializer.validated_data)
        title, build = REPORTS[report_type]
        columns, rows = build(request.user, filters)

        if request.query_params.get("export") == "csv":
            log_activity(request.user, "report.exported", None, f"Exported {title} report")
            name = f"netrivanta-{report_type}-{filters.date_from}-{filters.date_to}.csv"
            return csv_response(name, columns, rows)

        note = ""
        if report_type in SOURCE_REPORTS:
            # Remind anyone reading the report whether the data is simulated or real SNMP.
            # This is especially important for availability figures, which look authoritative.
            note = (f"Monitoring figures use {filters.source} measurements only."
                    if filters.source == "snmp" else
                    "Monitoring figures are SIMULATED measurements, not physical network data.")
        return Response({
            "title": title, "columns": columns, "rows": rows[:MAX_SCREEN_ROWS],
            "total": len(rows), "truncated": len(rows) > MAX_SCREEN_ROWS, "note": note,
            "date_from": filters.date_from, "date_to": filters.date_to,
        })
