import logging
from datetime import timedelta
from secrets import randbelow

from django.conf import settings
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.accounts.capabilities import require_play
from apps.accounts.models import User
from apps.bookings.services import confirm_booking, player_lock, reservable_slot
from apps.facilities.idempotency import fingerprint, request_key
from apps.facilities.models import ClaimKind, SlotClaim
from apps.facilities.scheduling_service import save_interval
from config.errors import DomainError

from . import halyk
from .models import CheckoutMode, Payment, PaymentState

logger = logging.getLogger(__name__)
HOLD = timedelta(minutes=50)
LINK_WINDOW = timedelta(minutes=20)
SETTLEMENT_GRACE = timedelta(minutes=20)
INVOICE_LIFETIME = timedelta(days=1)
CHECK_INTERVAL = timedelta(seconds=30)
TERMINAL_FAILURES = {"NOT_FOUND", "FAILED", "REJECT", "CANCEL", "CANCEL_OLD"}


def sandbox_required():
    if not settings.HALYK_SANDBOX:
        raise DomainError(503, "PAYMENT_DISABLED", "The Halyk sandbox is not enabled.")


def bank_link_expired(payment, instant):
    return (
        payment.link_opened_at is not None
        and instant >= payment.link_opened_at + INVOICE_LIFETIME + SETTLEMENT_GRACE
    )


@transaction.atomic
def begin(player_id, form, key):
    sandbox_required()
    key = request_key(key)
    digest = fingerprint(form)
    player_lock(player_id)
    require_play(User.objects.get(pk=player_id))
    previous = Payment.objects.filter(player_id=player_id, key=key).first()
    if previous:
        if previous.fingerprint != digest:
            raise DomainError(409, "IDEMPOTENCY_CONFLICT", "This request key was used with different data.")
        if previous.checkout_mode != settings.HALYK_CHECKOUT_MODE:
            raise DomainError(409, "PAYMENT_CLOSED", "The payment checkout mode changed.")
        return previous, False
    instant = timezone.now()
    venue, slot, amount, ends_at = reservable_slot(player_id, form, instant)
    if venue.is_sample or slot.starts_at <= instant + timedelta(hours=1):
        raise DomainError(409, "PAYMENT_UNAVAILABLE", "Choose a real venue slot starting more than an hour from now.")
    claim = SlotClaim(
        facility=venue, slot=slot, kind=ClaimKind.PAYMENT_HOLD, starts_at=slot.starts_at, ends_at=ends_at,
    )
    save_interval(claim)
    for _ in range(10):
        try:
            with transaction.atomic():
                invoice_id = str(randbelow(9 * 10**14) + 10**14)
                payment = Payment.objects.create(
                    player_id=player_id, claim=claim, key=key, fingerprint=digest,
                    invoice_id=invoice_id, invoice_suffix=invoice_id[-6:],
                    amount_kzt=amount, held_until=instant + HOLD, checkout_mode=settings.HALYK_CHECKOUT_MODE,
                )
            return payment, True
        except IntegrityError as exc:
            if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) not in {
                "payments_payment_invoice_id_key", "payments_payment_invoice_suffix_key",
            }:
                raise
    raise DomainError(503, "PAYMENT_UNAVAILABLE", "A payment reference could not be reserved. Try again.")


@transaction.atomic
def launch(payment_id, player_id):
    sandbox_required()
    require_play(User.objects.get(pk=player_id))
    payment = get_object_or_404(Payment.objects.select_for_update(), pk=payment_id, player_id=player_id)
    if payment.state != PaymentState.PENDING or payment.created_at + LINK_WINDOW <= timezone.now():
        raise DomainError(409, "PAYMENT_CLOSED", "This payment is no longer available.")
    if payment.checkout_mode != settings.HALYK_CHECKOUT_MODE:
        raise DomainError(409, "PAYMENT_CLOSED", "The payment checkout mode changed.")
    if payment.checkout_mode == CheckoutMode.WIDGET:
        if payment.created_at + timedelta(minutes=5) <= timezone.now():
            raise DomainError(409, "PAYMENT_CLOSED", "The time to open this checkout has passed.")
        try:
            parameters, lifetime = halyk.open_widget(payment)
        except halyk.ProviderError:
            raise DomainError(503, "PAYMENT_PROVIDER_UNAVAILABLE", "Halyk sandbox checkout is unavailable.") from None
        expires = timezone.now() + timedelta(seconds=lifetime)
        if expires + SETTLEMENT_GRACE > payment.held_until:
            raise DomainError(409, "PAYMENT_CLOSED", "The time to open this checkout has passed.")
        payment.widget_expires_at = max(expires, payment.widget_expires_at or expires)
        payment.save(update_fields=["widget_expires_at"])
        return payment, {"widget": parameters}
    if not payment.invoice_url:
        if timezone.now() > payment.created_at + timedelta(minutes=5):
            raise DomainError(409, "PAYMENT_CLOSED", "The time to open this checkout has passed.")
        try:
            payment.invoice_link_id, payment.invoice_url = halyk.create_invoice(payment, halyk.get_token())
        except halyk.ProviderError:
            raise DomainError(503, "PAYMENT_PROVIDER_UNAVAILABLE", "Halyk sandbox checkout is unavailable.") from None
        payment.link_opened_at = timezone.now()
        payment.save(update_fields=["invoice_link_id", "invoice_url", "link_opened_at"])
    return payment, {"checkout_url": payment.invoice_url}


@transaction.atomic
def due_payment(payment_id):
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    instant = timezone.now()
    awaiting_review = payment.checkout_mode == CheckoutMode.WIDGET and (
        payment.state == PaymentState.REVIEW and payment.transaction_id is None
    )
    if (not awaiting_review and payment.state not in {PaymentState.PENDING, PaymentState.REFUND_PENDING}) or (
        payment.checked_at and payment.checked_at > instant - CHECK_INTERVAL
    ):
        return None
    payment.checked_at = instant
    payment.save(update_fields=["checked_at"])
    return payment


@transaction.atomic
def settle(payment_id, state, remote_id):
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    if payment.state == PaymentState.REFUND_PENDING and state == "REFUND":
        payment.state = PaymentState.REFUNDED
        payment.save(update_fields=["state"])
        return
    awaiting_review = payment.checkout_mode == CheckoutMode.WIDGET and (
        payment.state == PaymentState.REVIEW and payment.transaction_id is None
    )
    if payment.state != PaymentState.PENDING and not awaiting_review:
        return

    instant = timezone.now()
    if state == "CHARGE":
        claim = SlotClaim.objects.select_for_update().select_related("facility__city").get(pk=payment.claim_id)
        payment.transaction_id = remote_id
        if claim.released_at or claim.kind != ClaimKind.PAYMENT_HOLD or claim.starts_at <= instant:
            payment.state = PaymentState.REVIEW
        else:
            claim.kind = ClaimKind.PRIVATE
            claim.save(update_fields=["kind"])
            payment.booking = confirm_booking(
                claim, payment.player_id, payment.amount_kzt, claim.facility, is_demo=True
            )
            payment.state = PaymentState.PAID
        payment.save(update_fields=["transaction_id", "booking", "state"])
    elif instant >= payment.held_until and state in TERMINAL_FAILURES and expiry_confirmed(payment, instant, state):
        SlotClaim.objects.filter(pk=payment.claim_id, released_at__isnull=True).update(released_at=instant)
        payment.state = PaymentState.FAILED
        payment.save(update_fields=["state"])
    elif instant >= payment.held_until and state == "NOT_FOUND" and payment.checkout_mode == CheckoutMode.WIDGET:
        payment.state = PaymentState.REVIEW
        payment.save(update_fields=["state"])


def expiry_confirmed(payment, instant, provider_state):
    if payment.checkout_mode == CheckoutMode.WIDGET:
        # An opened provider form can still be in 3-D Secure when status reports no transaction.
        return payment.widget_expires_at is None or (
            provider_state != "NOT_FOUND" and instant >= payment.widget_expires_at + SETTLEMENT_GRACE
        )
    return (
        not payment.invoice_link_id
        or (payment.link_closed_at and payment.link_closed_at <= instant - SETTLEMENT_GRACE)
        or bank_link_expired(payment, instant)
    )


def reconcile(payment_id):
    if not settings.HALYK_SANDBOX or (payment := due_payment(payment_id)) is None:
        return
    if not (payment.invoice_url or payment.widget_expires_at) and payment.held_until > timezone.now():
        return
    if payment.checkout_mode == CheckoutMode.WIDGET and payment.widget_expires_at is None:
        settle(payment.pk, "NOT_FOUND", None)
        return
    try:
        token = halyk.get_widget_status_token() if payment.checkout_mode == CheckoutMode.WIDGET else halyk.get_token()
        state, remote_id = halyk.verify(payment, token)
        if state == "AUTH" and payment.state in {PaymentState.PENDING, PaymentState.REVIEW}:
            operation = "charge" if payment.held_until > timezone.now() else "cancel"
            halyk.operate(remote_id, operation, token)
            state, remote_id = halyk.verify(payment, token)
        elif state == "CHARGE" and payment.state == PaymentState.REFUND_PENDING:
            halyk.operate(remote_id, "refund", token)
            state, remote_id = halyk.verify(payment, token)
        elif (
            payment.state == PaymentState.PENDING and state != "CHARGE" and payment.invoice_link_id
            and payment.link_closed_at is None and timezone.now() >= payment.created_at + LINK_WINDOW
            and not bank_link_expired(payment, timezone.now())
        ):
            halyk.deactivate_invoice(payment.invoice_link_id, token)
            Payment.objects.filter(pk=payment.pk, state=PaymentState.PENDING, link_closed_at__isnull=True).update(
                link_closed_at=timezone.now(),
            )
            state, remote_id = halyk.verify(payment, token)
        settle(payment.pk, state, remote_id)
    except halyk.ProviderError:
        logger.warning("Halyk sandbox verification unavailable for payment %s.", payment.pk)
