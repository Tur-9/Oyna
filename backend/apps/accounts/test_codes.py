import re
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from . import mail
from .models import AuthAttempt, EmailCode, OwnerStatus, Role, User
from .tests import ACCOUNT, AUTH, PASSWORD, post_with_csrf

EMAIL = ACCOUNT["email"].lower()
NEW_PASSWORD = "Harbour-Lantern!7731-Teal"


@override_settings(MAIL_URL="https://mail.example.test/send", MAIL_KEY="k" * 40, MAIL_CONSOLE=False)
class CodeTestCase(APITestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.sent = []
        def record(to, subject, text):
            self.sent.append((to, text))

        for name in ("send", "send_in_background"):
            patcher = patch.object(mail, name, side_effect=record)
            patcher.start()
            self.addCleanup(patcher.stop)

    def post(self, endpoint, body):
        with self.captureOnCommitCallbacks(execute=True):
            return post_with_csrf(self.client, endpoint, body)

    def code(self):
        return re.search(r"Oyna: (\d{6})", self.sent[-1][1]).group(1)

    def wrong_code(self):
        return f"{(int(self.code()) + 1) % 1_000_000:06d}"


class RegistrationCodeTests(CodeTestCase):
    def start(self, **extra):
        response = self.post("register", {**ACCOUNT, **extra})
        self.assertEqual(response.status_code, 202, response.json())
        return response.json()["verification_id"]

    def confirm(self, request_id, code):
        return self.post("register/confirm", {"verification_id": request_id, "code": code})

    def test_account_exists_only_after_the_code(self):
        request_id = self.start()
        self.assertFalse(User.objects.exists())
        self.assertEqual(self.sent[0][0], EMAIL)
        row = EmailCode.objects.get()
        self.assertNotIn(self.code(), row.code_hash)
        self.assertNotIn(PASSWORD, str(row.payload))
        self.assertEqual(self.confirm(request_id, self.code()).status_code, 201)
        self.assertTrue(User.objects.get().check_password(PASSWORD))
        self.assertFalse(EmailCode.objects.exists())
        self.assertEqual(self.confirm(request_id, self.code()).json()["error"]["code"], "INVALID_CODE")
        self.assertEqual(self.post("login", {"email": EMAIL, "password": PASSWORD}).status_code, 200)

    def test_owner_application_is_submitted_after_the_code(self):
        application = {
            "first_name": "Aru", "last_name": "Test", "phone": "+7 700 000 00 00",
            "business_type": "INDIVIDUAL", "consent": True,
        }
        request_id = self.start(role=Role.OWNER, verification=application)
        response = self.confirm(request_id, self.code())
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(User.objects.get().owner_status, OwnerStatus.PENDING)

    def test_five_wrong_codes_burn_the_code(self):
        request_id = self.start()
        for _ in range(5):
            self.assertEqual(self.confirm(request_id, self.wrong_code()).status_code, 400)
        self.assertEqual(EmailCode.objects.get().attempts, 5)
        self.assertEqual(self.confirm(request_id, self.code()).status_code, 400)
        self.assertFalse(User.objects.exists())

    def test_expired_code_is_refused(self):
        request_id = self.start()
        EmailCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.confirm(request_id, self.code()).status_code, 400)

    def test_resend_waits_replaces_the_code_and_is_limited(self):
        request_id = self.start()
        first = self.code()
        body = {"verification_id": request_id}
        self.assertEqual(self.post("register/resend", body).status_code, 429)
        for _ in range(2):
            EmailCode.objects.update(sent_at=timezone.now() - timedelta(minutes=2))
            self.assertEqual(self.post("register/resend", body).status_code, 204)
        EmailCode.objects.update(sent_at=timezone.now() - timedelta(minutes=2))
        self.assertEqual(self.post("register/resend", body).status_code, 429)
        self.assertEqual(len(self.sent), 3)
        if first != self.code():
            self.assertEqual(self.confirm(request_id, first).status_code, 400)
        self.assertEqual(self.confirm(request_id, self.code()).status_code, 201)

    def test_another_request_for_the_address_cannot_take_over(self):
        mine = self.start()
        my_code = self.code()
        theirs = self.start(password=NEW_PASSWORD)
        if my_code != self.code():
            self.assertEqual(self.confirm(theirs, my_code).status_code, 400)
        self.assertEqual(self.confirm(mine, my_code).status_code, 201)
        self.assertTrue(User.objects.get().check_password(PASSWORD))

    def test_existing_address_and_existing_accounts(self):
        User.objects.create_user(EMAIL, PASSWORD, display_name="Old")
        self.assertEqual(self.post("register", ACCOUNT).status_code, 409)
        self.assertEqual(self.post("login", {"email": EMAIL, "password": PASSWORD}).status_code, 200)
        self.assertEqual(self.sent, [])

    def test_failed_send_is_reported_and_leaves_nothing(self):
        with patch.object(mail, "send", side_effect=mail.MailError("down")), self.assertLogs("apps.accounts"):
            response = self.post("register", ACCOUNT)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "MAIL_UNAVAILABLE")
        self.assertFalse(EmailCode.objects.exists())

    def test_failed_sends_still_count_against_the_limit(self):
        with patch.object(mail, "send", side_effect=mail.MailError("down")) as send, self.assertLogs("apps.accounts"):
            for _ in range(5):
                self.post("register", ACCOUNT)
        self.assertEqual(send.call_count, 3)

    def test_the_daily_total_is_capped(self):
        with patch("apps.accounts.codes.DAILY_MAILS", 1):
            self.start()
            self.assertEqual(self.post("password-reset", {"email": "other@example.test"}).status_code, 429)

    @override_settings(MAIL_URL="", MAIL_KEY="")
    def test_without_mail_registration_stays_immediate_and_reset_says_so(self):
        self.assertEqual(self.post("register", ACCOUNT).status_code, 201)
        response = self.post("password-reset", {"email": EMAIL})
        self.assertEqual(response.status_code, 503)


class PasswordResetTests(CodeTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(EMAIL, PASSWORD, display_name="Player")

    def start(self, email=EMAIL):
        response = self.post("password-reset", {"email": email})
        self.assertEqual(response.status_code, 202)
        return response.json()["verification_id"]

    def confirm(self, request_id, code, password=NEW_PASSWORD):
        return self.post(
            "password-reset/confirm", {"verification_id": request_id, "code": code, "new_password": password}
        )

    def test_reset_changes_the_password_and_ends_old_sessions(self):
        other = APIClient(enforce_csrf_checks=True)
        post_with_csrf(other, "login", {"email": EMAIL, "password": PASSWORD})
        self.assertEqual(other.get(f"{AUTH}me/").status_code, 200)
        request_id = self.start()
        self.assertEqual(self.confirm(request_id, self.code()).status_code, 204)
        self.assertEqual(other.get(f"{AUTH}me/").status_code, 401)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        self.assertEqual(self.confirm(request_id, self.code()).status_code, 400)

    def test_weak_password_keeps_the_code(self):
        request_id = self.start()
        response = self.confirm(request_id, self.code(), "short")
        self.assertIn("new_password", response.json()["error"]["fields"])
        self.assertEqual(self.confirm(request_id, self.code()).status_code, 204)

    def test_unknown_address_looks_the_same_and_gets_no_mail(self):
        known = self.post("password-reset", {"email": EMAIL})
        unknown = self.post("password-reset", {"email": "nobody@example.test"})
        self.assertEqual((known.status_code, known.json().keys()), (unknown.status_code, unknown.json().keys()))
        self.assertEqual([to for to, _ in self.sent], [EMAIL])
        request_id = unknown.json()["verification_id"]
        wrong = self.confirm(request_id, "000000")
        self.assertEqual(wrong.json()["error"]["code"], "INVALID_CODE")
        EmailCode.objects.update(sent_at=timezone.now() - timedelta(minutes=2))
        self.assertEqual(self.post("password-reset/resend", {"verification_id": request_id}).status_code, 204)
        self.assertEqual(len(self.sent), 1)

    def test_suspended_account_gets_no_mail(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.start()
        self.assertEqual(self.sent, [])

    def test_code_stops_working_after_the_password_changes(self):
        request_id = self.start()
        self.user.set_password("Another-Passphrase!5520")
        self.user.save(update_fields=["password"])
        self.assertEqual(self.confirm(request_id, self.code()).status_code, 400)

    def test_registration_code_cannot_reset_a_password(self):
        response = self.post("register", {**ACCOUNT, "email": "new@example.test"})
        request_id = response.json()["verification_id"]
        self.assertEqual(self.confirm(request_id, self.code()).status_code, 400)

    def test_sends_to_one_address_are_limited(self):
        for _ in range(3):
            self.start()
        self.assertEqual(self.post("password-reset", {"email": EMAIL}).status_code, 429)
        self.assertGreater(AuthAttempt.objects.count(), 0)


@override_settings(MAIL_URL="https://mail.example.test/send", MAIL_KEY="secret", MAIL_CONSOLE=False)
class MailTransportTests(APITestCase):
    def test_script_answer_decides(self):
        with patch.object(mail, "urlopen", return_value=BytesIO(b'{"ok": true}')) as opened:
            mail.send("a@example.test", "Subject", "Text")
        self.assertIn(b'"key": "secret"', opened.call_args.args[0].data)
        for answer in (b'{"ok": false}', b"<html>sign in</html>", b"[]"):
            with patch.object(mail, "urlopen", return_value=BytesIO(answer)), self.assertRaises(mail.MailError):
                mail.send("a@example.test", "Subject", "Text")
