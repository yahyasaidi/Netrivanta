from rest_framework import serializers

from apps.accounts.models import User
from apps.incidents.models import Incident
from apps.inventory.models import NetworkDevice
from apps.maintenance.models import Intervention, Maintenance
from apps.maintenance.services import allowed_actions


class MaintenanceSerializer(serializers.ModelSerializer):
    device = serializers.PrimaryKeyRelatedField(queryset=NetworkDevice.objects.all())
    device_name = serializers.CharField(source="device.name", read_only=True)
    site_name = serializers.CharField(source="site.name", read_only=True)
    type_label = serializers.CharField(source="get_maintenance_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    assigned_to = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), allow_null=True, required=False
    )
    assigned_to_name = serializers.SerializerMethodField()
    is_overdue = serializers.BooleanField(read_only=True)
    allowed_actions = serializers.SerializerMethodField()

    class Meta:
        model = Maintenance
        fields = [
            "id", "reference", "device", "device_name", "site", "site_name", "maintenance_type",
            "type_label", "description", "status", "status_label", "scheduled_for",
            "estimated_minutes", "assigned_to", "assigned_to_name", "started_at",
            "completed_at", "work_performed", "notes", "is_overdue", "allowed_actions",
            "created_at", "updated_at",
        ]
        read_only_fields = ["site", "status", "started_at", "completed_at", "work_performed"]
        validators = []

    def get_assigned_to_name(self, obj) -> str | None:
        return obj.assigned_to.display_name if obj.assigned_to else None

    def get_allowed_actions(self, obj) -> list[str]:
        return allowed_actions(self.context["request"].user, obj)


class MaintenanceTransitionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["start", "complete", "cancel"])
    work_performed = serializers.CharField(required=False, allow_blank=True, default="")


class InterventionSerializer(serializers.ModelSerializer):
    device = serializers.PrimaryKeyRelatedField(queryset=NetworkDevice.objects.all())
    device_name = serializers.CharField(source="device.name", read_only=True)
    technician = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False)
    technician_name = serializers.CharField(source="technician.display_name", read_only=True)
    incident = serializers.PrimaryKeyRelatedField(
        queryset=Incident.objects.all(), allow_null=True, required=False
    )
    incident_reference = serializers.CharField(source="incident.reference", read_only=True,
                                               default=None)
    maintenance = serializers.PrimaryKeyRelatedField(
        queryset=Maintenance.objects.all(), allow_null=True, required=False
    )
    maintenance_reference = serializers.CharField(source="maintenance.reference", read_only=True,
                                                  default=None)
    outcome_label = serializers.CharField(source="get_outcome_display", read_only=True)

    class Meta:
        model = Intervention
        fields = [
            "id", "reference", "technician", "technician_name", "device", "device_name",
            "incident", "incident_reference", "maintenance", "maintenance_reference",
            "performed_at", "problem", "diagnostics", "actions_performed", "outcome",
            "outcome_label", "notes", "created_at", "updated_at",
        ]
