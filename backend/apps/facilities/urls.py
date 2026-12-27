from django.urls import path

from .management_api import (
    AdminFacilities,
    AdminFacilityDecision,
    AdminOwnerDecision,
    AdminOwners,
    OwnerBlock,
    OwnerBlocks,
    OwnerCalendar,
    OwnerFacilities,
    OwnerFacility,
    OwnerSlot,
    OwnerSlots,
)
from .photos import OwnerPhoto, OwnerPhotos
from .views import CityList, FacilityAvailability, FacilityDetail, FacilityList, PriceRange, SportList

urlpatterns = [
    path("owner/facilities/<uuid:pk>/photos/", OwnerPhotos.as_view()),
    path("owner/facilities/<uuid:pk>/photos/<int:photo>/", OwnerPhoto.as_view()),
    path("cities/", CityList.as_view()),
    path("sports/", SportList.as_view()),
    path("facilities/", FacilityList.as_view()),
    path("facilities/price-range/", PriceRange.as_view()),
    path("facilities/<uuid:pk>/", FacilityDetail.as_view()),
    path("facilities/<uuid:pk>/availability/", FacilityAvailability.as_view()),
    path("owner/facilities/", OwnerFacilities.as_view()),
    path("owner/facilities/<uuid:pk>/", OwnerFacility.as_view()),
    path("owner/facilities/<uuid:pk>/schedule/", OwnerCalendar.as_view()),
    path("owner/facilities/<uuid:pk>/slots/", OwnerSlots.as_view()),
    path("owner/facilities/<uuid:pk>/blocks/", OwnerBlocks.as_view()),
    path("owner/slots/<uuid:pk>/", OwnerSlot.as_view()),
    path("owner/blocks/<uuid:pk>/", OwnerBlock.as_view()),
    path("admin/owners/", AdminOwners.as_view()),
    path("admin/owners/<uuid:pk>/decision/", AdminOwnerDecision.as_view()),
    path("admin/facilities/", AdminFacilities.as_view()),
    path("admin/facilities/<uuid:pk>/decision/", AdminFacilityDecision.as_view()),
]
