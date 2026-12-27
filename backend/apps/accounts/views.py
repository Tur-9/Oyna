from contextlib import contextmanager

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.facilities.management.commands.seed_managers import EMAILS as MANAGER_EMAILS
from apps.verification.serializers import parse_application
from config.errors import DomainError, EmailExists, InvalidCredentials

from . import codes
from .mail import mail_enabled
from .models import CodePurpose, EmailCode, User
from .security import demo_blocks_account, enforce_account_limit, enforce_auth_limit
from .serializers import (
    AccountInput,
    CodeInput,
    CodeRequestInput,
    LoginSerializer,
    PasswordInput,
    RegistrationSerializer,
    ResendInput,
    ResetInput,
    UserSerializer,
    create_account,
)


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


def check_editable(request, operation):
    if settings.ISOLATED_DEMO:
        raise PermissionDenied("Account changes are disabled in the public demonstration.")
    enforce_account_limit(request.user.pk, operation, 20)


def locked_account(user_id):
    """Call inside a transaction."""
    user = User.objects.select_for_update(no_key=True).get(pk=user_id)
    # An administrator may have suspended the account since the request was authenticated.
    if not user.is_active:
        raise PermissionDenied("This account is not active.")
    return user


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
        if mail_enabled():
            email = form.validated_data["email"]
            if User.objects.filter(email=email).exists():
                raise EmailExists
            row = codes.start(request, CodePurpose.REGISTER, email, form.pending())
            return code_sent(row)
        with unique_email():
            user = form.save()
        return Response(UserSerializer(user).data, status=201)


def code_sent(row):
    return Response({"verification_id": str(row.pk), "email": row.email}, status=202)


def check_codes_allowed():
    if settings.ISOLATED_DEMO:
        raise PermissionDenied("Registration is disabled in the public demonstration.")
    if not mail_enabled():
        raise DomainError(503, "MAIL_UNAVAILABLE", "Email codes are not set up on this site yet.")


def create_verified_account(row):
    data = dict(row.payload)
    application = None
    if "verification" in data:
        application, _ = parse_application(data["role"], data.pop("verification"))
    with unique_email():
        return create_account(
            email=data["email"], display_name=data["display_name"], role=data["role"],
            password_hash=data["password"], application=application,
        )


class RegisterConfirmView(AnonymousAccountView):
    def post(self, request):
        check_codes_allowed()
        enforce_auth_limit(request, "code", 100)
        form = CodeInput(data=request.data)
        form.is_valid(raise_exception=True)
        user = codes.redeem(
            CodePurpose.REGISTER, form.validated_data["verification_id"],
            form.validated_data["code"], create_verified_account,
        )
        return Response(UserSerializer(user).data, status=201)


class RegisterResendView(AnonymousAccountView):
    def post(self, request):
        check_codes_allowed()
        form = ResendInput(data=request.data)
        form.is_valid(raise_exception=True)
        codes.resend(request, CodePurpose.REGISTER, form.validated_data["verification_id"], lambda row: True)
        return Response(status=204)


def reset_fingerprint(user):
    # A code stops working once the password or the address changes.
    return salted_hmac("oyna.password-reset", f"{user.pk}:{user.password}:{user.email}", algorithm="sha256").hexdigest()


def reset_account(payload, *, lock=False):
    """The account a reset request was made for, if it can still be reset."""
    if "user" not in payload:
        return None
    users = User.objects.select_for_update(no_key=True) if lock else User.objects
    user = users.filter(pk=payload["user"], is_active=True).first()
    if user is None or not constant_time_compare(payload["fingerprint"], reset_fingerprint(user)):
        return None
    return user


class PasswordResetView(AnonymousAccountView):
    def post(self, request):
        check_codes_allowed()
        form = CodeRequestInput(data=request.data)
        form.is_valid(raise_exception=True)
        email = form.validated_data["email"]
        user = User.objects.filter(email=email, is_active=True).first()
        payload = {"user": str(user.pk), "fingerprint": reset_fingerprint(user)} if user else {}
        # The demo managers' addresses receive no mail.
        deliverable = user is not None and email not in MANAGER_EMAILS
        row = codes.start(request, CodePurpose.RESET, email, payload, recipient_exists=deliverable)
        return code_sent(row)


class PasswordResetResendView(AnonymousAccountView):
    def post(self, request):
        check_codes_allowed()
        form = ResendInput(data=request.data)
        form.is_valid(raise_exception=True)
        codes.resend(
            request, CodePurpose.RESET, form.validated_data["verification_id"],
            lambda row: reset_account(row.payload) is not None,
        )
        return Response(status=204)


class PasswordResetConfirmView(AnonymousAccountView):
    def post(self, request):
        check_codes_allowed()
        enforce_auth_limit(request, "code", 100)
        form = ResetInput(data=request.data)
        form.is_valid(raise_exception=True)
        password = form.validated_data["new_password"]

        def change_password(row):
            user = reset_account(row.payload, lock=True)
            if user is None:
                raise codes.invalid_code()
            try:
                validate_password(password, user)
            except DjangoValidationError as exc:
                raise ValidationError({"new_password": exc.messages}) from exc
            # The new hash also signs out every session opened with the old password.
            user.set_password(password)
            user.save(update_fields=["password"])
            EmailCode.objects.filter(purpose=CodePurpose.RESET, email=row.email).exclude(pk=row.pk).delete()

        codes.redeem(
            CodePurpose.RESET, form.validated_data["verification_id"], form.validated_data["code"], change_password
        )
        return Response(status=204)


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
        check_editable(request, "account")
        form = AccountInput(data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        password = data.pop("current_password", "")
        with unique_email():
            user = locked_account(request.user.pk)
            # Others see this name next to the "Verified" mark, so it stays as it was when approved.
            if user.is_verified and data.get("display_name", user.display_name) != user.display_name:
                raise ValidationError({"display_name": ["The name cannot be changed after verification."]})
            if data.get("email", user.email) != user.email:
                # Startup seeding finds the demo manager accounts by these addresses.
                if {user.email, data["email"]} & set(MANAGER_EMAILS):
                    raise ValidationError({"email": ["This email is reserved."]})
                confirm_password(user, password)
            for field, value in data.items():
                setattr(user, field, value)
            if data:
                user.save(update_fields=list(data))
        return Response(UserSerializer(user).data)


class PasswordView(AccountView):
    def post(self, request):
        # A separate budget: profile edits must not use up the attempts needed to secure an account.
        check_editable(request, "password")
        form = PasswordInput(data=request.data)
        form.is_valid(raise_exception=True)
        with transaction.atomic():
            user = locked_account(request.user.pk)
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
