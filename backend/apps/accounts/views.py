from contextlib import contextmanager

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from config.errors import EmailExists, InvalidCredentials

from .models import User
from .security import demo_blocks_account, enforce_account_limit, enforce_auth_limit
from .serializers import AccountInput, LoginSerializer, PasswordInput, RegistrationSerializer, UserSerializer


@contextmanager
def unique_email():
    try:
        with transaction.atomic():
            yield
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if constraint in {"accounts_user_email_key", "unique_case_insensitive_email"}:
            raise EmailExists from exc
        raise


def editable_account(request):
    """The signed-in account, locked for a change to its own sign-in data."""
    if settings.ISOLATED_DEMO:
        raise PermissionDenied("Account changes are disabled in the public demonstration.")
    enforce_account_limit(request.user.pk, "account", 20)
    return request.user.pk


def confirm_password(user, password):
    if not user.check_password(password):
        raise ValidationError({"current_password": ["Enter your current password."]})


@method_decorator([never_cache, csrf_protect], name="dispatch")
class AccountView(APIView):
    pass


class CsrfView(AccountView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"csrfToken": get_token(request._request)})


class AnonymousAccountView(AccountView):
    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.user.is_authenticated:
            raise PermissionDenied("Sign out before using another account.")


class RegisterView(AnonymousAccountView):
    def post(self, request):
        if settings.ISOLATED_DEMO:
            raise PermissionDenied("Registration is disabled in the public demonstration.")
        enforce_auth_limit(request, "register", 20)
        form = RegistrationSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        with unique_email():
            user = form.save()
        return Response(UserSerializer(user).data, status=201)


class LoginView(AnonymousAccountView):
    def post(self, request):
        form = LoginSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        enforce_auth_limit(request, "login", 40, form.validated_data["email"])
        user = authenticate(request._request, **form.validated_data)
        if user is None or demo_blocks_account(user):
            raise InvalidCredentials
        login(request._request, user)
        return Response(UserSerializer(user).data)


class LogoutView(AccountView):
    def post(self, request):
        logout(request._request)
        return Response(status=204)


class MeView(AccountView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        # Name and phone on a verification application are separate and stay as they were reviewed.
        user_id = editable_account(request)
        form = AccountInput(data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        password = data.pop("current_password", "")
        with unique_email():
            user = User.objects.select_for_update(no_key=True).get(pk=user_id)
            if data.get("email", user.email) != user.email:
                confirm_password(user, password)
            for field, value in data.items():
                setattr(user, field, value)
            if data:
                user.save(update_fields=list(data))
        return Response(UserSerializer(user).data)


class PasswordView(AccountView):
    def post(self, request):
        user_id = editable_account(request)
        form = PasswordInput(data=request.data)
        form.is_valid(raise_exception=True)
        with transaction.atomic():
            user = User.objects.select_for_update(no_key=True).get(pk=user_id)
            confirm_password(user, form.validated_data["current_password"])
            try:
                validate_password(form.validated_data["new_password"], user)
            except DjangoValidationError as exc:
                raise ValidationError({"new_password": exc.messages}) from exc
            user.set_password(form.validated_data["new_password"])
            user.save(update_fields=["password"])
        # Other devices are signed out by the changed password; this one stays signed in.
        update_session_auth_hash(request._request, user)
        return Response(status=204)
