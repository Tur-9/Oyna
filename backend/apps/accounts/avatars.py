"""Profile pictures uploaded by their owner."""

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_safe
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.facilities.management_api import parsed
from apps.facilities.photos import image_type

from .models import Avatar, User
from .security import enforce_account_limit
from .serializers import UserSerializer
from .views import AccountView

MAX_AVATAR_BYTES = 2 * 1024 * 1024


class AvatarInput(serializers.Serializer):
    file = serializers.FileField()


class OwnAvatar(AccountView):
    parser_classes = [MultiPartParser]

    def post(self, request):
        # Counted outside the transaction, so refused uploads still use up the limit.
        enforce_account_limit(request.user.pk, "avatar", 30)
        upload = parsed(AvatarInput, request.data)["file"]
        content = upload.read(MAX_AVATAR_BYTES + 1) if upload.size <= MAX_AVATAR_BYTES else b""
        kind = image_type(content) if 0 < len(content) <= MAX_AVATAR_BYTES else None
        if kind is None:
            raise serializers.ValidationError({"file": ["Upload a JPG, PNG or WebP image up to 2 MB."]})
        with transaction.atomic():
            User.objects.select_for_update(no_key=True).get(pk=request.user.pk)
            Avatar.objects.filter(user=request.user).delete()
            Avatar.objects.create(user=request.user, content_type=kind[1], data=content)
        return Response(UserSerializer(request.user).data, status=201)

    def delete(self, request):
        Avatar.objects.filter(user=request.user).delete()
        return Response(UserSerializer(request.user).data)


@require_safe
def avatar_image(request, pk):
    # The address holds a random id and is handed out only with the profile it belongs to.
    image = get_object_or_404(Avatar, pk=pk, user__is_active=True)
    reply = HttpResponse(bytes(image.data), content_type=image.content_type)
    reply["Cache-Control"] = "public, max-age=3600"
    reply["X-Content-Type-Options"] = "nosniff"
    return reply
