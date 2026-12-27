"""Outgoing mail over HTTPS.

Free Render services cannot open SMTP ports, so messages are handed to a small Google Apps
Script (deployment/mail_script.gs) that sends them from the Gmail account that deployed it.
"""

import json
import logging
from http.client import HTTPException
from threading import BoundedSemaphore, Thread
from urllib.request import Request, urlopen

from django.conf import settings

logger = logging.getLogger(__name__)


# Requests that wait for the mail service at once; the server has only four threads.
_waiting = BoundedSemaphore(2)


class MailError(Exception):
    pass


def mail_enabled():
    return settings.MAIL_CONSOLE or bool(settings.MAIL_URL.startswith("https://") and settings.MAIL_KEY)


def send(to, subject, text):
    """Send while a request waits. Refuses at once when others are already waiting."""
    if not _waiting.acquire(blocking=False):
        raise MailError("Too many messages are being sent.")
    try:
        _send(to, subject, text)
    finally:
        _waiting.release()


def _send(to, subject, text):
    if settings.MAIL_CONSOLE:
        logger.warning("Mail to %s: %s\n%s", to, subject, text)
        return
    body = json.dumps({"key": settings.MAIL_KEY, "to": to, "subject": subject, "text": text}).encode()
    request = Request(settings.MAIL_URL, data=body, headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=10) as response:
            # Apps Script answers 200 even when it refuses, so the body decides.
            sent = json.load(response).get("ok") is True
    except (OSError, HTTPException, ValueError, AttributeError) as exc:
        raise MailError(type(exc).__name__) from exc
    if not sent:
        raise MailError("The mail script refused the message.")


def send_in_background(to, subject, text):
    """For requests whose duration must not show whether a message was sent."""

    def run():
        try:
            _send(to, subject, text)
        except MailError as exc:
            logger.error("Mail was not sent: %s", exc)

    Thread(target=run, daemon=True).start()
