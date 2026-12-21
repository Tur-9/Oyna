import json
from decimal import Decimal
from re import fullmatch
from secrets import token_urlsafe
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)
from uuid import UUID

from django.conf import settings

from .models import CheckoutMode

OAUTH = "https://test-epay-oauth.epayment.kz/oauth2/token"
API = "https://test-epay-api.epayment.kz"
SCOPE = "webapi usermanagement email_send verification statement statistics payment"


class ProviderError(Exception):
    """A bank request cannot be completed or verified."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


client = build_opener(NoRedirect())


def request_json(address, *, method="GET", body=None, token=None, content_type="application/json"):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = content_type
    try:
        request = Request(address, data=body, headers=headers, method=method)
        with client.open(request, timeout=6) as response:
            raw = response.read(64 * 1024)
            value = json.loads(raw, parse_float=Decimal) if raw else {}
    except (HTTPError, URLError, ValueError, TimeoutError, UnicodeDecodeError):
        raise ProviderError("Halyk sandbox request failed.") from None
    if not isinstance(value, dict):
        raise ProviderError("Unexpected Halyk sandbox response.")
    return value


def oauth(credentials, scope, **context):
    client_id, secret, terminal = credentials
    return request_json(
        OAUTH,
        method="POST",
        content_type="application/x-www-form-urlencoded",
        body=urlencode({
            "grant_type": "client_credentials", "scope": scope,
            "client_id": client_id, "client_secret": secret, "terminal": terminal, **context,
        }).encode(),
    )


def widget_credentials():
    values = (settings.HALYK_WIDGET_CLIENT_ID, settings.HALYK_WIDGET_CLIENT_SECRET, settings.HALYK_WIDGET_TERMINAL_ID)
    if not all(values):
        raise ProviderError("Halyk retail sandbox credentials are not configured.")
    return values


def get_token():
    result = oauth((settings.HALYK_CLIENT_ID, settings.HALYK_CLIENT_SECRET, settings.HALYK_TERMINAL_ID), SCOPE)
    token = result.get("access_token")
    if not isinstance(token, str) or not token:
        raise ProviderError("Halyk sandbox authorization failed.")
    return token


def get_widget_status_token():
    result = oauth(widget_credentials(), SCOPE)
    token = result.get("access_token")
    if not isinstance(token, str) or not token:
        raise ProviderError("Halyk retail sandbox authorization failed.")
    return token


def open_widget(payment):
    credentials = widget_credentials()
    token = oauth(credentials, "payment", invoiceID=payment.invoice_id,
                  amount=payment.amount_kzt, currency="KZT", secret_hash=token_urlsafe(32))
    expires = str(token.get("expires_in", ""))
    access = token.get("access_token")
    if (
        not isinstance(access, str) or not access or token.get("token_type") != "Bearer"
        or not fullmatch(r"[1-9][0-9]{0,3}", expires) or int(expires) > 1200
    ):
        raise ProviderError("Halyk returned an invalid or unexpectedly long widget token.")
    returned = f"{settings.PAYMENT_RETURN_ORIGIN.rstrip('/')}/booking-payment/{payment.pk}"
    return {
        "invoiceId": payment.invoice_id, "accountId": str(payment.pk),
        "terminal": credentials[2], "amount": payment.amount_kzt, "currency": "KZT",
        "description": "Oyna sports venue booking (sandbox)", "language": "rus",
        "backLink": returned, "failureBackLink": returned, "autoBackLink": False,
        "auth": {"access_token": access, "expires_in": expires, "token_type": "Bearer"},
    }, int(expires)


def create_invoice(payment, token):
    returned = f"{settings.PAYMENT_RETURN_ORIGIN.rstrip('/')}/booking-payment/{payment.pk}"
    result = request_json(
        f"{API}/invoice", method="POST", token=token, body=json.dumps({
            "shop_id": settings.HALYK_SHOP_ID, "invoice_id": payment.invoice_id,
            "amount": payment.amount_kzt, "currency": "KZT", "language": "rus",
            "description": "Oyna sports venue booking (sandbox)", "expire_period": "1d",
            "account_id": str(payment.pk), "back_link": returned, "failure_back_link": returned,
        }).encode(),
    )
    url = result.get("invoice_url")
    link_id = str(result.get("id", ""))
    if not isinstance(url, str) or not fullmatch(r"[A-Za-z0-9-]{1,80}", link_id):
        raise ProviderError("Halyk invoice contains invalid checkout data.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise ProviderError("Halyk invoice links to an invalid destination.") from None
    if (
        str(result.get("invoice_id")) != payment.invoice_id
        or result.get("shop_id") != settings.HALYK_SHOP_ID
        or result.get("amount") != payment.amount_kzt
        or parts.scheme != "https" or parts.hostname is None
        or not (parts.hostname.startswith("test-epay") and parts.hostname.endswith(".epayment.kz"))
        or parts.username is not None or parts.password is not None or port not in {None, 443}
    ):
        raise ProviderError("Halyk invoice does not match this booking.")
    return link_id, url


def deactivate_invoice(link_id, token):
    if not fullmatch(r"[A-Za-z0-9-]{1,80}", link_id):
        raise ProviderError("Invalid Halyk checkout reference.")
    request_json(f"{API}/deactivate/invoice-links/{link_id}", method="PUT", token=token)


def verify(payment, token):
    result = request_json(f"{API}/check-status/payment/transaction/{payment.invoice_id}", token=token)
    code = str(result.get("resultCode"))
    if code == "102":
        return "NOT_FOUND", None
    record = result.get("transaction")
    if not isinstance(record, dict):
        raise ProviderError("Halyk transaction verification is unavailable.")
    status = str(record.get("statusName", "")).upper()
    terminal = settings.HALYK_WIDGET_TERMINAL_ID if payment.checkout_mode == CheckoutMode.WIDGET else settings.HALYK_TERMINAL_ID
    if code not in {"100", "101", "107"} or (
        str(record.get("invoiceID")) != payment.invoice_id
        or record.get("currency") != "KZT"
        or (record.get("terminal") or record.get("terminalID")) != terminal
        or record.get("accountID") not in {None, "", str(payment.pk)}
    ):
        raise ProviderError("Halyk transaction does not match this booking.")
    try:
        transaction_id = UUID(str(record["id"]))
    except (KeyError, ValueError):
        raise ProviderError("Halyk transaction reference is invalid.") from None
    if payment.transaction_id and transaction_id != payment.transaction_id:
        raise ProviderError("Halyk returned a different transaction for this invoice.")
    if status in {"CHARGE", "AUTH"} and (
        result.get("resultCode") not in {"100", 100}
        or str(record.get("reasonCode")) != "0"
        or record.get("orgAmount", record.get("amount")) != payment.amount_kzt
        or (status == "CHARGE" and record.get("amount") != payment.amount_kzt)
    ):
        raise ProviderError("Halyk transaction amount or settlement is unverified.")
    if status == "REFUND" and record.get("payoutAmount") != payment.amount_kzt:
        raise ProviderError("Halyk refund amount is unverified.")
    return status, transaction_id


def operate(transaction_id, operation, token):
    if operation not in {"charge", "refund", "cancel"}:
        raise ValueError("Unsupported Halyk operation.")
    return request_json(f"{API}/operation/{transaction_id}/{operation}", method="POST", token=token, body=b"")
