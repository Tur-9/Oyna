from datetime import timedelta

from django.utils.timezone import now

from apps.accounts.codes import purge_expired
from apps.accounts.models import AuthAttempt
from apps.matches.models import MatchStatus, OpenMatch
from apps.matches.services import expire_match

from .notifications import remind


def expire_due_matches(at=None):
    ids = OpenMatch.objects.filter(status=MatchStatus.OPEN, cutoff_at__lte=at or now()).values_list("pk", flat=True)
    return sum(expire_match(match_id) for match_id in ids.iterator(chunk_size=100))


def maintain_reservations():
    remind()
    AuthAttempt.objects.filter(expires_at__lt=now() - timedelta(hours=1)).delete()
    purge_expired()
