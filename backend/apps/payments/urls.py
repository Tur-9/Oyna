from django.urls import path

from .demo_views import Checkout, CheckoutCancel, CheckoutPayment, Checkouts
from .views import BookingPayment, BookingPayments, PaymentLaunch, PaymentOptions, PaymentRefresh

urlpatterns = [
    path("demo-checkouts/", Checkouts.as_view()),
    path("demo-checkouts/<uuid:pk>/", Checkout.as_view()),
    path("demo-checkouts/<uuid:pk>/pay/", CheckoutPayment.as_view()),
    path("demo-checkouts/<uuid:pk>/cancel/", CheckoutCancel.as_view()),
    path("booking-payments/options/", PaymentOptions.as_view()),
    path("booking-payments/", BookingPayments.as_view()),
    path("booking-payments/<uuid:pk>/", BookingPayment.as_view()),
    path("booking-payments/<uuid:pk>/launch/", PaymentLaunch.as_view()),
    path("booking-payments/<uuid:pk>/refresh/", PaymentRefresh.as_view()),
]
