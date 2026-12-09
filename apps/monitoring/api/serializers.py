from rest_framework import serializers

from apps.monitoring.models import MonitoringConfig, MonitoringEvent, MonitoringRecord, Scenario


class ConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = MonitoringConfig
        fields = [
            "enabled", "provider", "scenario", "snmp_credential", "interval_seconds",
            "failure_threshold", "recovery_threshold", "latency_warning_ms", "loss_warning_pct",
            "auto_incident", "consecutive_failures", "last_check_at", "next_check_at", "last_error",
        ]
        read_only_fields = ["scenario", "consecutive_failures", "last_check_at", "next_check_at",
                            "last_error"]

    def validate(self, attrs):
        def current(name):
            return attrs.get(name, getattr(self.instance, name, None))

        if current("provider") == "snmp":
            if not current("snmp_credential"):
                raise serializers.ValidationError(
                    {"snmp_credential": "SNMP monitoring needs a credential name."}
                )
            if current("interval_seconds") < 60:
                raise serializers.ValidationError(
                    {"interval_seconds": "SNMP checks must be at least 60 seconds apart."}
                )
        return attrs


class RecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = MonitoringRecord
        fields = ["id", "checked_at", "source", "outcome", "response_time_ms",
                  "packet_loss_pct", "error"]


class EventSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    incident_reference = serializers.CharField(source="incident.reference", read_only=True,
                                               default=None)

    class Meta:
        model = MonitoringEvent
        fields = ["id", "occurred_at", "kind", "kind_label", "source", "detail", "incident",
                  "incident_reference"]


class SimulateSerializer(serializers.Serializer):
    scenario = serializers.ChoiceField(choices=Scenario.choices)
    run_checks = serializers.IntegerField(min_value=0, max_value=10, default=0)
