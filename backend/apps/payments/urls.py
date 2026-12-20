from django.urls import path

from .views import BookingPayment, BookingPayments, PaymentLaunch, PaymentOptions, PaymentRefresh

urlpatterns = [
    path("booking-payments/options/", PaymentOptions.as_view()),
    path("booking-payments/", BookingPayments.as_view()),
    path("booking-payments/<uuid:pk>/", BookingPayment.as_view()),
    path("booking-payments/<uuid:pk>/launch/", PaymentLaunch.as_view()),
    path("booking-payments/<uuid:pk>/refresh/", PaymentRefresh.as_view()),
]
