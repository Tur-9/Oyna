"""Venue photos uploaded by their owner."""

from uuid import UUID

from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_safe
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.accounts.security import enforce_account_limit

from .management_api import OwnerView, own_facilities, parsed
from .models import Facility, FacilityImage, FacilityPhoto
from .scheduling_service import approved_owner, facility_lock
from .serializers import OwnedFacilitySerializer

MAX_PHOTO_BYTES = 2 * 1024 * 1024
MAX_PHOTOS = 8
MAX_PHOTOS_PER_OWNER = 60


def image_type(data):
    """Trust the bytes, not the file name or the declared type."""
    if data.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in data[-1024:]:
        return "jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in data[-1024:]:
        return "png", "image/png"
    if (
        data[:4] == b"RIFF" and data[8:16] in {b"WEBPVP8 ", b"WEBPVP8L", b"WEBPVP8X"}
        # The container states its own length, so trailing or missing bytes are refused.
        and int.from_bytes(data[4:8], "little") + 8 in {len(data), len(data) - 1}
    ):
        return "webp", "image/webp"
    return None


class PhotoInput(serializers.Serializer):
    file = serializers.FileField()
    alt_text = serializers.CharField(required=False, allow_blank=True, max_length=120, default="")


def response(request, venue_id, status=200):
    return Response(OwnedFacilitySerializer(own_facilities(request).get(pk=venue_id)).data, status=status)


class OwnerPhotos(OwnerView):
    parser_classes = [MultiPartParser]

    def post(self, request, pk):
        approved_owner(request.user)
        # Counted outside the transaction, so refused uploads still use up the limit.
        enforce_account_limit(request.user.pk, "facility-photo", 60)
        return self.store(request, pk)

    @transaction.atomic
    def store(self, request, pk):
        venue = facility_lock(request.user.pk, pk)
        data = parsed(PhotoInput, request.data)
        upload = data["file"]
        content = upload.read(MAX_PHOTO_BYTES + 1) if upload.size <= MAX_PHOTO_BYTES else b""
        kind = image_type(content) if 0 < len(content) <= MAX_PHOTO_BYTES else None
        if kind is None:
            raise serializers.ValidationError({"file": ["Upload a JPG, PNG or WebP image up to 2 MB."]})
        if venue.photos.count() >= MAX_PHOTOS:
            raise serializers.ValidationError({"file": [f"A venue can have up to {MAX_PHOTOS} photos."]})
        if FacilityImage.objects.filter(facility__owner_id=request.user.pk).count() >= MAX_PHOTOS_PER_OWNER:
            raise serializers.ValidationError(
                {"file": [f"An account can store up to {MAX_PHOTOS_PER_OWNER} photos."]}
            )
        image = FacilityImage.objects.create(facility=venue, content_type=kind[1], data=content)
        last = venue.photos.order_by("-display_order").first()
        FacilityPhoto.objects.create(
            facility=venue,
            url=f"/media/facility-photos/{image.pk.hex}.{kind[0]}",
            alt_text=data["alt_text"] or venue.name,
            display_order=last.display_order + 1 if last else 0,
        )
        return response(request, venue.pk, 201)


class OwnerPhoto(OwnerView):
    @transaction.atomic
    def delete(self, request, pk, photo):
        venue = facility_lock(request.user.pk, pk)
        record = get_object_or_404(FacilityPhoto, pk=photo, facility=venue)
        prefix = "/media/facility-photos/"
        if record.url.startswith(prefix):
            name = record.url.removeprefix(prefix).partition(".")[0]
            FacilityImage.objects.filter(pk=UUID(name), facility=venue).delete()
        record.delete()
        return response(request, venue.pk)


@require_safe
def facility_image(request, name):
    try:
        identifier = UUID(name.partition(".")[0])
    except ValueError:
        raise Http404 from None
    image = get_object_or_404(FacilityImage.objects.select_related("facility"), pk=identifier)
    public = Facility.objects.catalog().filter(pk=image.facility_id).exists()
    viewer = request.user
    # Photos of a venue that is not listed are visible only to its owner and administrators.
    if not public and not (
        viewer.is_authenticated and (viewer.pk == image.facility.owner_id or viewer.role == Role.ADMIN)
    ):
        raise Http404
    reply = HttpResponse(bytes(image.data), content_type=image.content_type)
    reply["Cache-Control"] = "public, max-age=3600" if public else "private, no-store"
    reply["X-Content-Type-Options"] = "nosniff"
    return reply
