"""Six digit codes that prove control of an email address."""

import logging
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework.exceptions import Throttled

from config.errors import DomainError

from . import mail
from .models import CodePurpose, EmailCode
from .security import enforce_auth_limit, enforce_limit

logger = logging.getLogger(__name__)

CODE_MINUTES = 10
# A code can be sent again for this long; after that the person starts over.
REQUEST_MINUTES = 30
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60
DAILY_MAILS = 80

SUBJECTS = {
    CodePurpose.REGISTER: "Oyna: код для регистрации",
    CodePurpose.RESET: "Oyna: код для сброса пароля",
}


def _hash(row_id, code):
    return salted_hmac("oyna.email-code", f"{row_id}:{code}", algorithm="sha256").hexdigest()


def _message(code):
    return (
        f"Ваш код Oyna: {code}\n"
        f"Он действует {CODE_MINUTES} минут. Никому его не сообщайте.\n"
        "Если вы не запрашивали код, просто не отвечайте на это письмо.\n\n"
        f"Your Oyna code: {code}. It is valid for {CODE_MINUTES} minutes.\n"
        f"Сіздің Oyna кодыңыз: {code}. Ол {CODE_MINUTES} минут жарамды."
    )


def _limit_sends(request, purpose, email):
    """Call with no transaction open: the counts must stay even when the send then fails."""
    enforce_auth_limit(request, "mail", 20)
    enforce_limit(f"mail:{purpose}:{email}", 3)
    # Bounds how many codes, and so how many guesses, one address can get in a day.
    enforce_limit(f"mail-day:{purpose}:{email}", 10, minutes=24 * 60)
    # A personal Gmail account may mail about 100 recipients a day. Charged for unknown
    # addresses too, so that reaching it says nothing about an account.
    enforce_limit("mail-day:all", DAILY_MAILS, minutes=24 * 60)


def _deliver(row, code, recipient_exists):
    """Also outside any transaction: a slow mail service must not hold row locks."""
    if row.purpose == CodePurpose.RESET:
        # Unknown addresses get the same answer in the same time, and no message.
        if recipient_exists:
            mail.send_in_background(row.email, SUBJECTS[row.purpose], _message(code))
        return
    try:
        mail.send(row.email, SUBJECTS[row.purpose], _message(code))
    except mail.MailError as exc:
        logger.error("Mail was not sent: %s", exc)
        raise DomainError(
            503, "MAIL_UNAVAILABLE", "We could not send the code. Try again in a few minutes."
        ) from exc


def _renew(row):
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = timezone.now()
    row.code_hash = _hash(row.pk, code)
    row.attempts = 0
    row.sent_at = now
    row.expires_at = now + timedelta(minutes=CODE_MINUTES)
    return code


def _oldest_live():
    return timezone.now() - timedelta(minutes=REQUEST_MINUTES)


def purge_expired():
    """Pending forms hold personal data, so they do not stay past their lifetime."""
    EmailCode.objects.filter(created_at__lte=_oldest_live()).delete()


def start(request, purpose, email, payload, *, recipient_exists=True):
    _limit_sends(request, purpose, email)
    purge_expired()
    row = EmailCode(purpose=purpose, email=email, payload=payload)
    code = _renew(row)
    row.save()
    try:
        _deliver(row, code, recipient_exists)
    except DomainError:
        row.delete()
        raise
    return row


def invalid_code():
    return DomainError(
        400, "INVALID_CODE", "The code is wrong or has expired.",
        fields={"code": ["The code is wrong or has expired."]},
    )


def _live(row_id, purpose):
    return EmailCode.objects.filter(pk=row_id, purpose=purpose, created_at__gt=_oldest_live())


def _resendable(row):
    if row is None:
        raise invalid_code()
    wait = RESEND_SECONDS - (timezone.now() - row.sent_at).total_seconds()
    if wait > 0:
        raise Throttled(wait=wait)
    return row


def resend(request, purpose, row_id, recipient_exists):
    row = _resendable(_live(row_id, purpose).first())
    _limit_sends(request, purpose, row.email)
    with transaction.atomic():
        # Checked again under the lock: only one of two parallel requests sends.
        row = _resendable(_live(row_id, purpose).select_for_update().first())
        code = _renew(row)
        row.save(update_fields=["code_hash", "attempts", "sent_at", "expires_at"])
    _deliver(row, code, recipient_exists(row))


def redeem(purpose, row_id, code, use):
    """Run `use(row)` once for the right code. If it raises, the code stays valid."""
    with transaction.atomic():
        row = _live(row_id, purpose).select_for_update().first()
        if row is not None and row.attempts < MAX_ATTEMPTS and row.expires_at > timezone.now():
            if constant_time_compare(row.code_hash, _hash(row.pk, code)):
                result = use(row)
                row.delete()
                return result
            row.attempts += 1
            row.save(update_fields=["attempts"])
    # Raised outside the transaction, so the counted attempt is kept.
    raise invalid_code()
