from rest_framework import serializers

from apps.core.models import ActivityLog


class ActivitySerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = ActivityLog
        fields = ["id", "actor_name", "action", "target_type", "target_id", "description", "created_at"]

    def get_actor_name(self, obj) -> str:
        return obj.actor.display_name if obj.actor else "System"
