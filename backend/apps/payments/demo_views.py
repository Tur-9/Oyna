from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts.security import enforce_account_limit
from apps.accounts.serializers import StrictSerializer
from apps.bookings.views import BookerView, RecordView, ReservationInput
from apps.facilities.management_api import parsed

from . import demo
from .providers import provider


class PayInput(StrictSerializer):
    method = serializers.ChoiceField(choices=provider().methods)
    outcome = serializers.ChoiceField(choices=("success", "failure"), default="success")


class Checkouts(BookerView):
    def post(self, request):
        data = parsed(ReservationInput, request.data)
        enforce_account_limit(request.user.pk, "demo-checkout", 60)
        body, status = demo.start(request.user.pk, data, request.headers.get("Idempotency-Key", ""))
        return Response(body, status=status)


class Checkout(RecordView):
    def get(self, request, pk):
        return Response(demo.checkout_data(get_object_or_404(demo.owned(request.user.pk), pk=pk)))


class CheckoutPayment(BookerView):
    def post(self, request, pk):
        data = parsed(PayInput, request.data)
        return Response(demo.pay(
            request.user.pk, pk, data["method"], data["outcome"] == "failure",
            request.headers.get("Idempotency-Key", ""),
        ))


class CheckoutCancel(RecordView):
    def post(self, request, pk):
        return Response(demo.abandon(request.user.pk, pk))
