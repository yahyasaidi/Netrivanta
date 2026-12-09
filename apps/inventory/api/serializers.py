from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from apps.accounts.models import Role, User
from apps.inventory.models import NetworkDevice, Site

ACTIVE_TECHNICIANS = User.objects.filter(role=Role.TECHNICIAN, is_active=True)


def technician_name(user) -> str | None:
    return user.display_name if user else None


class SiteSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(
        max_length=30,
        validators=[UniqueValidator(queryset=Site.objects.all(), lookup="iexact",
                                    message="A site with this reference already exists.")],
    )
    responsible_technician = serializers.PrimaryKeyRelatedField(
        queryset=ACTIVE_TECHNICIANS, allow_null=True, required=False
    )
    responsible_technician_name = serializers.SerializerMethodField()
    device_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Site
        fields = [
            "id", "name", "reference", "address", "description", "responsible_technician",
            "responsible_technician_name", "status", "device_count", "created_at", "updated_at",
        ]
        read_only_fields = ["status"]

    def get_responsible_technician_name(self, obj) -> str | None:
        return technician_name(obj.responsible_technician)


class DeviceSerializer(serializers.ModelSerializer):
    asset_reference = serializers.CharField(
        max_length=40,
        validators=[UniqueValidator(queryset=NetworkDevice.objects.all(), lookup="iexact",
                                    message="A device with this asset reference already exists.")],
    )
    assigned_technician = serializers.PrimaryKeyRelatedField(
        queryset=ACTIVE_TECHNICIANS, allow_null=True, required=False
    )
    assigned_technician_name = serializers.SerializerMethodField()
    site_name = serializers.CharField(source="site.name", read_only=True)
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    status = serializers.CharField(source="effective_status", read_only=True)
    provider = serializers.SerializerMethodField()
    monitoring_enabled = serializers.SerializerMethodField()

    class Meta:
        model = NetworkDevice
        fields = [
            "id", "name", "asset_reference", "category", "category_label", "management_ip",
            "manufacturer", "model", "serial_number", "site", "site_name", "physical_location",
            "installation_date", "description", "assigned_technician", "assigned_technician_name",
            "criticality", "status", "last_success_at", "provider", "monitoring_enabled",
            "is_active", "deactivated_at", "created_at", "updated_at",
        ]
        read_only_fields = ["last_success_at", "is_active", "deactivated_at"]
        validators = []  # per-site IP uniqueness is checked in the service

    def get_assigned_technician_name(self, obj) -> str | None:
        return technician_name(obj.assigned_technician)

    def get_provider(self, obj) -> str | None:
        config = getattr(obj, "monitoring", None)
        return config.provider if config else None

    def get_monitoring_enabled(self, obj) -> bool:
        config = getattr(obj, "monitoring", None)
        return bool(config and config.enabled)


class TransferSerializer(serializers.Serializer):
    target_site = serializers.PrimaryKeyRelatedField(queryset=Site.objects.all())
