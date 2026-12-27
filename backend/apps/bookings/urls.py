from django.urls import path

from .owner import ManualBookings, OwnerBookingCancel, OwnerBookingDetail, OwnerStatistics
from .views import OwnerBookings, PlayerBooking, PlayerBookings, PlayerCancellation

urlpatterns = [
    path("bookings/", PlayerBookings.as_view()),
    path("bookings/<uuid:pk>/", PlayerBooking.as_view()),
    path("bookings/<uuid:pk>/cancel/", PlayerCancellation.as_view()),
    path("owner/bookings/", OwnerBookings.as_view()),
    path("owner/bookings/<uuid:pk>/", OwnerBookingDetail.as_view()),
    path("owner/bookings/<uuid:pk>/cancel/", OwnerBookingCancel.as_view()),
    path("owner/facilities/<uuid:pk>/manual-bookings/", ManualBookings.as_view()),
    path("owner/stats/", OwnerStatistics.as_view()),
]
