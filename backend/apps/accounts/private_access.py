"""Password entry for private tournaments and matches. Both use these functions.

The record keeps only a password hash (`make_password`). Whoever types the password right is remembered
in their session, tied to that hash, so a changed password shuts everyone out again until they know it.
Participants and hosts are let in by the caller's own rules, without the password.
"""

from django.contrib.auth.hashers import check_password, make_password
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework import serializers

from config.errors import DomainError

from .security import enforce_limit
from .serializers import StrictSerializer

SESSION_KEY = "private_access"
ATTEMPTS_PER_PERSON = 5
ATTEMPTS_PER_DAY = 20
# High enough that a full tournament gets in, and that locking others out takes a hundred accounts.
ATTEMPTS_PER_RECORD = 500
PASSWORD_MIN = 6
__all__ = ["PasswordInput", "make_password", "password_field", "require_unlock", "unlock", "unlocked"]


def password_field(**extra):
    return serializers.CharField(min_length=PASSWORD_MIN, max_length=64, **extra)


class PasswordInput(StrictSerializer):
    password = serializers.CharField(max_length=64)


def _proof(stored):
    return salted_hmac("oyna.private-access", stored, algorithm="sha256").hexdigest()


def unlock(request, kind, pk, password, stored):
    """Check a typed password. Call outside a transaction, so that a failed attempt stays counted."""
    record = f"private:{kind}:{pk}"
    enforce_limit(f"{record}:user:{request.user.pk}", ATTEMPTS_PER_PERSON)
    enforce_limit(f"{record}:user:{request.user.pk}:day", ATTEMPTS_PER_DAY, minutes=24 * 60)
    enforce_limit(record, ATTEMPTS_PER_RECORD)
    if not check_password(password, stored):
        raise DomainError(403, "WRONG_PASSWORD", "The password is not correct.")
    request.session[SESSION_KEY] = {**request.session.get(SESSION_KEY, {}), f"{kind}:{pk}": _proof(stored)}


def unlocked(request, kind, pk, stored):
    proof = request.session.get(SESSION_KEY, {}).get(f"{kind}:{pk}", "")
    return constant_time_compare(proof, _proof(stored))


def require_unlock(request, kind, pk, stored):
    if not unlocked(request, kind, pk, stored):
        raise DomainError(403, "PASSWORD_REQUIRED", "Enter the password first.")
