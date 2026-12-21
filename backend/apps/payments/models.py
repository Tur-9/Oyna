from uuid import uuid4

from django.conf import settings
from django.db import models


class PaymentState(models.TextChoices):
    PENDING = "PENDING", "Awaiting payment"
    PAID = "PAID", "Paid"
    FAILED = "FAILED", "Expired or unsuccessful"
    REVIEW = "REVIEW", "Needs review"
    REFUND_PENDING = "REFUND_PENDING", "Refund pending"
    REFUNDED = "REFUNDED", "Refunded"


class CheckoutMode(models.TextChoices):
    INVOICE = "INVOICE", "Hosted invoice"
    WIDGET = "WIDGET", "Embedded sandbox widget"


class Payment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    claim = models.OneToOneField("facilities.SlotClaim", on_delete=models.PROTECT)
    booking = models.OneToOneField("bookings.Booking", null=True, blank=True, on_delete=models.PROTECT)
    key = models.CharField(max_length=128)
    fingerprint = models.CharField(max_length=64)
    invoice_id = models.CharField(max_length=15, unique=True)
    invoice_suffix = models.CharField(max_length=6, unique=True)
    invoice_link_id = models.CharField(max_length=80, blank=True)
    invoice_url = models.URLField(max_length=600, blank=True)
    checkout_mode = models.CharField(max_length=7, choices=CheckoutMode, default=CheckoutMode.INVOICE)
    widget_expires_at = models.DateTimeField(null=True, blank=True)
    transaction_id = models.UUIDField(unique=True, null=True, blank=True)
    amount_kzt = models.PositiveBigIntegerField()
    state = models.CharField(max_length=14, choices=PaymentState, default=PaymentState.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    held_until = models.DateTimeField()
    link_opened_at = models.DateTimeField(null=True, blank=True)
    link_closed_at = models.DateTimeField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("player", "key"), name="unique_booking_payment_key"),
            models.CheckConstraint(condition=models.Q(amount_kzt__gt=0), name="positive_booking_payment_amount"),
        ]
