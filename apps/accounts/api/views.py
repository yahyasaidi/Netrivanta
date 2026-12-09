from django.contrib.auth import update_session_auth_hash
from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import services
from apps.accounts.models import Role, User
from apps.accounts.permissions import IsAdministrator, has_role

from .serializers import (
    PasswordChangeSerializer,
    ProfileSerializer,
    UserSerializer,
    UserSummarySerializer,
)


class MeView(APIView):
    @extend_schema(responses=ProfileSerializer)
    def get(self, request):
        return Response(ProfileSerializer(request.user).data)

    @extend_schema(request=ProfileSerializer, responses=ProfileSerializer)
    def patch(self, request):
        serializer = ProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class MyPasswordView(APIView):
    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            services.set_password(
                actor=request.user,
                user=request.user,
                password=serializer.validated_data["new_password"],
            )
        except DjangoValidationError as error:
            raise ValidationError({"new_password": error.messages}) from error
        update_session_auth_hash(request, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TechnicianListView(APIView):
    """Active technicians, for assignment lists. Available to administrators and supervisors."""

    permission_classes = []

    @extend_schema(responses=UserSummarySerializer(many=True))
    def get(self, request):
        if not has_role(request.user, Role.ADMINISTRATOR, Role.SUPERVISOR):
            self.permission_denied(request)
        technicians = User.objects.filter(role=Role.TECHNICIAN, is_active=True).order_by(
            "first_name", "username"
        )
        return Response(UserSummarySerializer(technicians, many=True).data)


class UserViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAdministrator]
    serializer_class = UserSerializer
    queryset = User.objects.order_by("username")
    filterset_fields = ["role", "is_active"]
    search_fields = ["username", "first_name", "last_name", "email"]
    ordering_fields = ["username", "first_name", "role", "last_login", "date_joined"]

    def perform_create(self, serializer):
        data = dict(serializer.validated_data)
        password = data.pop("password", None)
        if not password:
            raise ValidationError({"password": ["An initial password is required."]})
        try:
            serializer.instance = services.create_user(
                actor=self.request.user, password=password, **data
            )
        except DjangoValidationError as error:
            raise ValidationError({"password": error.messages}) from error

    def perform_update(self, serializer):
        data = dict(serializer.validated_data)
        password = data.pop("password", None)
        user = services.update_user(actor=self.request.user, user=serializer.instance, **data)
        if password:
            try:
                services.set_password(actor=self.request.user, user=user, password=password)
            except DjangoValidationError as error:
                raise ValidationError({"password": error.messages}) from error

    @extend_schema(request=None, responses=UserSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        user = services.set_user_active(actor=request.user, user=self.get_object(), active=True)
        return Response(UserSerializer(user).data)

    @extend_schema(request=None, responses=UserSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        user = services.set_user_active(actor=request.user, user=self.get_object(), active=False)
        return Response(UserSerializer(user).data)
