from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.facilities.test_sprint_2 import client_for

from .models import Avatar, User

AVATAR = "/api/v1/auth/avatar/"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32 + b"IEND\xaeB`\x82"


@override_settings(DEBUG=False)
class AvatarTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("avatar@example.test", display_name="Avatar")
        self.actor = client_for(self.user)

    def upload(self, content, name="me.png"):
        token = self.actor.get("/api/v1/auth/csrf/").json()["csrfToken"]
        return self.actor.post(
            AVATAR, {"file": SimpleUploadedFile(name, content)}, format="multipart", HTTP_X_CSRFTOKEN=token
        )

    def test_upload_replaces_and_removes_the_picture(self):
        first = self.upload(PNG).json()["avatar_url"]
        image = self.client.get(first)
        self.assertEqual((image.status_code, image["Content-Type"], image.content), (200, "image/png", PNG))
        second = self.upload(PNG).json()["avatar_url"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.client.get(first).status_code, 404)
        self.assertEqual(Avatar.objects.count(), 1)
        token = self.actor.get("/api/v1/auth/csrf/").json()["csrfToken"]
        self.assertEqual(self.actor.delete(AVATAR, HTTP_X_CSRFTOKEN=token).json()["avatar_url"], "")
        self.assertEqual(self.client.get(second).status_code, 404)

    def test_only_a_signed_in_user_can_upload_a_real_image_within_the_limit(self):
        for content in (b"<svg onload=alert(1)>", PNG + b"0" * (2 * 1024 * 1024)):
            self.assertEqual(self.upload(content).status_code, 400)
        self.assertFalse(Avatar.objects.exists())
        self.assertIn(self.client.post(AVATAR, {}, format="multipart").status_code, (401, 403))
