"""Validation and encryption of uploaded verification documents."""

from base64 import urlsafe_b64encode
from hashlib import sha256
from pathlib import PurePosixPath

from cryptography.fernet import Fernet
from django.conf import settings
from rest_framework.exceptions import ValidationError

# Nginx caps the upload request just above this, below Django's in-memory threshold,
# so an unencrypted copy is never written to a temporary file behind the proxy.
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
MAX_DOCUMENTS = 5
MAX_DOCUMENTS_PER_ACCOUNT = 30

# extension -> (content type, leading bytes, marker that must appear near the end)
ALLOWED = {
    ".pdf": ("application/pdf", b"%PDF-", b"%%EOF"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n", b"IEND"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff", b"\xff\xd9"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff", b"\xff\xd9"),
}


def _fail(message):
    raise ValidationError({"file": [message]})


def read_upload(upload):
    """Return (filename, content_type, data) after checking the size and the actual bytes."""
    if upload is None:
        _fail("Choose a file.")
    if upload.size > MAX_DOCUMENT_BYTES:
        _fail("The file must be 2 MB or smaller.")
    name = PurePosixPath(upload.name.replace("\\", "/")).name
    rule = ALLOWED.get(PurePosixPath(name).suffix.lower())
    if rule is None:
        _fail("Upload a PDF, JPG or PNG file.")
    content_type, start, end = rule
    data = upload.read(MAX_DOCUMENT_BYTES + 1)
    if len(data) > MAX_DOCUMENT_BYTES or not data.startswith(start) or end not in data[-1024:]:
        _fail("The file content does not match its type.")
    printable = "".join(c for c in name if c.isprintable())
    suffix = PurePosixPath(printable).suffix
    return printable[: 120 - len(suffix)].removesuffix(suffix) + suffix, content_type, data


def _cipher():
    secret = settings.DOCUMENT_KEY or settings.SECRET_KEY
    return Fernet(urlsafe_b64encode(sha256(b"oyna.verification.document:" + secret.encode()).digest()))


def encrypt(data):
    return _cipher().encrypt(data)


def decrypt(token):
    return _cipher().decrypt(bytes(token))
