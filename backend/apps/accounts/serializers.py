from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from apps.verification.serializers import parse_application
from apps.verification.services import submit

from .models import OwnerStatus, Role, User, avatar_url


class UserSerializer(serializers.ModelSerializer):
    can_book = serializers.SerializerMethodField()
    avatar_url = serializers.SerializerMethodField()

    def get_avatar_url(self, user):
        return avatar_url(user.pk)

    def get_can_book(self, user):
        # Demo mode opens booking to every user account.
        return user.role == Role.PLAYER or (settings.DEMO_BOOKING and user.role != Role.ADMIN)

    class Meta:
        model = User
        fields = ("id", "email", "display_name", "role", "owner_status", "organizer_status", "can_book", "avatar_url")


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict):
            unexpected = data.keys() - self.fields.keys()
            if unexpected:
                raise serializers.ValidationError(
                    {field: ["This field is not allowed."] for field in unexpected}
                )
        return super().to_internal_value(data)


class LoginSerializer(StrictSerializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(trim_whitespace=False, max_length=128, write_only=True)

    def validate_email(self, email):
        return User.objects.normalize_email(email)


class AccountInput(StrictSerializer):
    display_name = serializers.CharField(max_length=80)
    email = serializers.EmailField(max_length=254)
    # Needed only when the sign-in address changes.
    current_password = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False, max_length=128, write_only=True
    )

    def validate_email(self, email):
        return User.objects.normalize_email(email)


class PasswordInput(StrictSerializer):
    current_password = serializers.CharField(trim_whitespace=False, max_length=128, write_only=True)
    new_password = serializers.CharField(trim_whitespace=False, max_length=128, write_only=True)


class RegistrationSerializer(LoginSerializer):
    display_name = serializers.CharField(max_length=80)
    role = serializers.ChoiceField(choices=[Role.PLAYER, Role.OWNER, Role.ORGANIZER], default=Role.PLAYER)

    verification = serializers.DictField(required=False, write_only=True)

    def validate(self, attrs):
        if attrs["role"] == Role.PLAYER:
            if "verification" in attrs:
                raise serializers.ValidationError({"verification": ["Players do not need verification."]})
        else:
            try:
                attrs["verification"], _ = parse_application(attrs["role"], attrs.get("verification", {}))
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"verification": exc.detail}) from exc
        user = User(email=attrs["email"], display_name=attrs["display_name"])
        try:
            validate_password(attrs["password"], user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        application = validated_data.pop("verification", None)
        role = validated_data["role"]
        user = User.objects.create_user(
            **validated_data,
            owner_status=OwnerStatus.PENDING if role == Role.OWNER else None,
            organizer_status=OwnerStatus.PENDING if role == Role.ORGANIZER else None,
        )
        if application is not None:
            submit(user.pk, role, application)
            user.refresh_from_db()
        return user
