from datetime import timedelta

from django.db.models import Count, Q
from django.utils.timezone import now

from apps.accounts.codes import purge_expired
from apps.accounts.models import AuthAttempt
from apps.matches.models import CAPACITY, MatchStatus, OpenMatch
from apps.matches.services import expire_match, settle_match

from .notifications import remind


def confirm_full_matches(at):
    """Matches are confirmed by the tenth join. One filled another way, such as by a data migration, is here."""
    ids = (
        OpenMatch.objects.filter(status=MatchStatus.OPEN, cutoff_at__gt=at, needs_review=False)
        .annotate(taken=Count("participations", filter=Q(participations__released_at__isnull=True)))
        .filter(taken=CAPACITY)
        .values_list("pk", flat=True)
    )
    for match_id in list(ids):
        settle_match(match_id)


def expire_due_matches(at=None):
    confirm_full_matches(at or now())
    ids = OpenMatch.objects.filter(status=MatchStatus.OPEN, cutoff_at__lte=at or now()).values_list("pk", flat=True)
    return sum(expire_match(match_id) for match_id in ids.iterator(chunk_size=100))


def maintain_reservations():
    remind()
    AuthAttempt.objects.filter(expires_at__lt=now() - timedelta(hours=1)).delete()
    purge_expired()
