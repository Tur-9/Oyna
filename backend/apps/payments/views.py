from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.views import AccountView
from apps.bookings.views import PlayerView, ReservationInput
from apps.facilities.management_api import parsed
from apps.facilities.schedule import iso_utc

from .models import Payment
from .services import begin, launch, reconcile


def data(payment):
    return {
        "id": str(payment.pk),
        "state": payment.state,
        "amount_kzt": payment.amount_kzt,
        "held_until": iso_utc(payment.held_until),
        "booking_id": str(payment.booking_id) if payment.booking_id else None,
        "sandbox": True,
        "checkout_mode": payment.checkout_mode,
    }


class PaymentOptions(AccountView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"halyk_sandbox": settings.HALYK_SANDBOX, "demo_booking": settings.DEMO_BOOKING})


class BookingPayments(PlayerView):
    def post(self, request):
        row, created = begin(
            request.user.pk, parsed(ReservationInput, request.data), request.headers.get("Idempotency-Key", ""),
        )
        return Response(data(row), status=201 if created else 200)


class BookingPayment(PlayerView):
    def get(self, request, pk):
        return Response(data(get_object_or_404(Payment, pk=pk, player=request.user)))


class PaymentLaunch(PlayerView):
    def post(self, request, pk):
        row, checkout = launch(pk, request.user.pk)
        return Response({**data(row), **checkout})


class PaymentRefresh(PlayerView):
    def post(self, request, pk):
        row = get_object_or_404(Payment, pk=pk, player=request.user)
        reconcile(row.pk)
        row.refresh_from_db()
        return Response(data(row))
