from rest_framework import serializers

from apps.accounts.models import User
from apps.incidents.models import Incident, IncidentNote
from apps.incidents.selectors import allowed_actions
from apps.inventory.models import NetworkDevice


class NoteSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    class Meta:
        model = IncidentNote
        fields = ["id", "kind", "body", "author_name", "created_at"]
        read_only_fields = ["kind", "created_at"]

    def get_author_name(self, obj) -> str:
        return obj.author.display_name if obj.author else "Monitoring"


class IncidentSerializer(serializers.ModelSerializer):
    device = serializers.PrimaryKeyRelatedField(queryset=NetworkDevice.objects.all())
    device_name = serializers.CharField(source="device.name", read_only=True)
    site_name = serializers.CharField(source="site.name", read_only=True)
    severity_label = serializers.CharField(source="get_severity_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    reported_by_name = serializers.SerializerMethodField()
    assigned_to_name = serializers.SerializerMethodField()
    priority = serializers.ChoiceField(choices=Incident._meta.get_field("priority").choices,
                                       required=False)

    class Meta:
        model = Incident
        fields = [
            "id", "reference", "title", "description", "device", "device_name", "site",
            "site_name", "severity", "severity_label", "priority", "status", "status_label",
            "source", "reported_by_name", "assigned_to", "assigned_to_name", "resolution",
            "created_at", "updated_at", "resolved_at", "closed_at",
        ]
        read_only_fields = ["site", "status", "source", "assigned_to", "resolution",
                            "resolved_at", "closed_at"]
        validators = []

    def get_reported_by_name(self, obj) -> str:
        return obj.reported_by.display_name if obj.reported_by else "Monitoring"

    def get_assigned_to_name(self, obj) -> str | None:
        return obj.assigned_to.display_name if obj.assigned_to else None


class IncidentDetailSerializer(IncidentSerializer):
    notes = NoteSerializer(many=True, read_only=True)
    allowed_actions = serializers.SerializerMethodField()

    class Meta(IncidentSerializer.Meta):
        fields = [*IncidentSerializer.Meta.fields, "notes", "allowed_actions"]

    def get_allowed_actions(self, obj) -> list[str]:
        return allowed_actions(self.context["request"].user, obj)


class AssignSerializer(serializers.Serializer):
    technician = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), allow_null=True)


class TransitionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["start", "resolve", "reopen", "close"])
    resolution = serializers.CharField(required=False, allow_blank=True, default="")
