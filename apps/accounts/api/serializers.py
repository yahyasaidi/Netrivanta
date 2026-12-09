from django.contrib.auth.validators import UnicodeUsernameValidator
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from apps.accounts.models import User


class UserSummarySerializer(serializers.ModelSerializer):
    """Minimal representation for drop-down lists."""

    display_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "display_name", "role"]


class UserSerializer(serializers.ModelSerializer):
    username = serializers.CharField(
        max_length=150,
        validators=[
            UnicodeUsernameValidator(),
            UniqueValidator(queryset=User.objects.all(), lookup="iexact"),
        ],
    )
    email = serializers.EmailField(required=False, allow_blank=True)
    display_name = serializers.CharField(read_only=True)
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)

    class Meta:
        model = User
        fields = [
            "id", "username", "first_name", "last_name", "display_name", "email", "phone",
            "role", "is_active", "last_login", "date_joined", "password",
        ]
        read_only_fields = ["is_active", "last_login", "date_joined"]


class ProfileSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "display_name", "email", "phone", "role"]
        read_only_fields = ["username", "role"]


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)

    def validate_current_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("The current password is incorrect.")
        return value
