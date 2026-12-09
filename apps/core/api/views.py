from rest_framework.generics import ListAPIView

from apps.accounts.permissions import IsAdministrator
from apps.core.models import ActivityLog

from .serializers import ActivitySerializer


class ActivityListView(ListAPIView):
    permission_classes = [IsAdministrator]
    serializer_class = ActivitySerializer
    queryset = ActivityLog.objects.select_related("actor")
    filterset_fields = ["action", "target_type"]
    search_fields = ["description", "action", "actor__username"]
    ordering_fields = ["created_at"]
