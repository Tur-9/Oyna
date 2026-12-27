"""Friends, and asking a friend into a match one is already on."""

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response

from apps.accounts.capabilities import PLAYER_ROLES, can_play, require_play
from apps.bookings.views import PlayerView
from apps.facilities.management_api import parsed
from apps.operations.models import NoticeKind, Notification
from apps.operations.notifications import notify
from config.errors import DomainError

from .models import Friendship
from .queries import invitable_profiles, public_profiles
from .serializers import EmptyInput
from .views import abbreviated_player

PAGE = "/community/friends"


def between(first, second):
    return Friendship.objects.filter(
        Q(sender_id=first, recipient_id=second) | Q(sender_id=second, recipient_id=first)
    )


def public_name(player_id):
    """The name other players may be told, or nothing when the profile is not published."""
    return public_profiles().filter(pk=player_id).values_list("display_name", flat=True).first() or ""


def pair_key(kind, sender, recipient):
    # One notice a day for a pair, so that asking and withdrawing cannot flood an inbox.
    return f"{kind}:{str(sender)[:18]}:{str(recipient)[:18]}:{timezone.localdate():%y%m%d}"


def require_friend(player_id, friend_id):
    """The friend's account, if the two are friends and the friend can still play."""
    row = between(player_id, friend_id).filter(accepted_at__isnull=False).select_related(
        "sender", "recipient"
    ).first()
    friend = None if row is None else row.recipient if row.sender_id == player_id else row.sender
    if friend is None or not friend.is_active or friend.role not in PLAYER_ROLES or not can_play(friend):
        raise DomainError(404, "NOT_FRIENDS", "Only a friend can be invited.")
    return friend


def state(row, actor):
    if row is None:
        return None
    status = "FRIENDS" if row.accepted_at else "OUTGOING" if row.sender_id == actor else "INCOMING"
    return {"id": str(row.pk), "status": status}


def require_published(player_id):
    if name := public_name(player_id):
        return name
    raise DomainError(409, "PUBLIC_PROFILE_REQUIRED", "Publish your profile before adding friends.")


class FriendList(PlayerView):
    def get(self, request):
        actor = request.user.pk
        # Friends come first, so that a pile of requests never pushes them off the list.
        rows = list(Friendship.objects.filter(Q(sender_id=actor) | Q(recipient_id=actor))
                    .order_by(F("accepted_at").desc(nulls_last=True), "-created_at", "id")[:200])
        others = [row.recipient_id if row.sender_id == actor else row.sender_id for row in rows]
        profiles = public_profiles().in_bulk(others)
        return Response([
            {**state(row, actor), "player": abbreviated_player(other, profiles)}
            for row, other in zip(rows, others, strict=True)
        ])


class PlayerFriendship(PlayerView):
    """Where the signed-in player stands with a published profile, and asking to be friends."""

    def get(self, request, pk):
        return Response({"friendship": state(between(request.user.pk, pk).first(), request.user.pk)})

    @transaction.atomic
    def post(self, request, pk):
        require_play(request.user)
        parsed(EmptyInput, request.data)
        actor = request.user.pk
        if pk == actor:
            raise DomainError(409, "OWN_PROFILE", "This is your own profile.")
        get_object_or_404(invitable_profiles(), pk=pk)
        name = require_published(actor)
        row = between(actor, pk).select_for_update().first()
        created = row is None
        if created:
            try:
                with transaction.atomic():
                    row = Friendship.objects.create(sender_id=actor, recipient_id=pk)
            except IntegrityError:  # The other player asked at the same moment.
                row, created = between(actor, pk).select_for_update().get(), False
        if created:
            notify([pk], NoticeKind.FRIEND_REQUEST, pair_key("friend", actor, pk), name, PAGE)
        elif not row.accepted_at and row.recipient_id == actor:
            accept(row, name)
        return Response({"friendship": state(row, actor)}, status=201 if created else 200)


def accept(row, name):
    row.accepted_at = timezone.now()
    row.save(update_fields=["accepted_at"])
    key = pair_key("accepted", row.recipient_id, row.sender_id)
    notify([row.sender_id], NoticeKind.FRIEND_ACCEPTED, key, name, PAGE)


def invitation(friend_id, inviter_id, match_id, title, link):
    """Tell a friend about a match. Asking again brings the same notice back with the link that works now."""
    key = f"invite:{match_id}:{inviter_id}"
    notify([friend_id], NoticeKind.MATCH_INVITED, key, title, link, public_name(inviter_id))
    Notification.objects.filter(recipient_id=friend_id, event_key=key).update(location=link, read_at=None)


class FriendshipAction(PlayerView):
    @transaction.atomic
    def post(self, request, pk, action):
        parsed(EmptyInput, request.data)
        actor = request.user.pk
        row = get_object_or_404(
            Friendship.objects.select_for_update().filter(Q(sender_id=actor) | Q(recipient_id=actor)), pk=pk
        )
        if action == "accept":
            require_play(request.user)
            if row.recipient_id != actor:
                raise DomainError(403, "FORBIDDEN", "This action belongs to the other party.")
            if not row.accepted_at:
                accept(row, require_published(actor))
            return Response({"friendship": state(row, actor)})
        if action == "remove":
            # Declining a request, withdrawing one and ending a friendship all leave the two unconnected.
            row.delete()
            return Response({"friendship": None})
        raise DomainError(404, "NOT_FOUND", "This friend action is unavailable.")
