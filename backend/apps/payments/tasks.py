from celery import shared_task
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .models import CheckoutMode, Payment, PaymentState
from .services import CHECK_INTERVAL, reconcile


@shared_task
def reconcile_sandbox_payments():
    if not settings.HALYK_SANDBOX:
        return
    stale = timezone.now() - CHECK_INTERVAL
    ids = Payment.objects.filter(
        Q(checked_at__isnull=True) | Q(checked_at__lte=stale),
        Q(state__in=[PaymentState.PENDING, PaymentState.REFUND_PENDING])
        | Q(state=PaymentState.REVIEW, checkout_mode=CheckoutMode.WIDGET, transaction_id__isnull=True),
    ).order_by("checked_at", "created_at").values_list("pk", flat=True)[:20]
    for pk in ids:
        reconcile(pk)
