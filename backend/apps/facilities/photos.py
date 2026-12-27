"""Venue photos uploaded by their owner."""

from uuid import UUID

from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_safe
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.accounts.security import enforce_account_limit

from .management_api import OwnerView, own_facilities, parsed
from .models import FacilityImage, FacilityPhoto
from .scheduling_service import facility_lock
from .serializers import OwnedFacilitySerializer

MAX_PHOTO_BYTES = 2 * 1024 * 1024
MAX_PHOTOS = 8


def image_type(data):
    """Trust the bytes, not the file name or the declared type."""
    if data.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in data[-1024:]:
        return "jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in data[-1024:]:
        return "png", "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


class PhotoInput(serializers.Serializer):
    file = serializers.FileField()
    alt_text = serializers.CharField(required=False, allow_blank=True, max_length=120, default="")


def response(request, venue_id, status=200):
    return Response(OwnedFacilitySerializer(own_facilities(request).get(pk=venue_id)).data, status=status)


class OwnerPhotos(OwnerView):
    parser_classes = [MultiPartParser]

    @transaction.atomic
    def post(self, request, pk):
        enforce_account_limit(request.user.pk, "facility-photo", 60)
        venue = facility_lock(request.user.pk, pk)
        data = parsed(PhotoInput, request.data)
        upload = data["file"]
        content = upload.read(MAX_PHOTO_BYTES + 1) if upload.size <= MAX_PHOTO_BYTES else b""
        kind = image_type(content) if 0 < len(content) <= MAX_PHOTO_BYTES else None
        if kind is None:
            raise serializers.ValidationError({"file": ["Upload a JPG, PNG or WebP image up to 2 MB."]})
        if venue.photos.count() >= MAX_PHOTOS:
            raise serializers.ValidationError({"file": [f"A venue can have up to {MAX_PHOTOS} photos."]})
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
    image = get_object_or_404(FacilityImage, pk=identifier)
    reply = HttpResponse(bytes(image.data), content_type=image.content_type)
    reply["Cache-Control"] = "public, max-age=86400"
    reply["X-Content-Type-Options"] = "nosniff"
    return reply
