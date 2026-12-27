"""Who is on a match, as other people are allowed to see them."""

from django.db.models import Q

from apps.accounts.models import Avatar, User
from apps.community.queries import public_profiles


def roster(players, viewer, named=()):
    """One entry per player id, in order.

    A name, picture and profile link are given only for a published profile. Viewers also see themselves.
    Ids in `named`, the organiser of a match, are shown by account name without a profile link.
    """
    me = viewer.pk if viewer is not None and viewer.is_authenticated else None
    names = dict(public_profiles().filter(player_id__in=players).values_list("player_id", "display_name"))
    shown = Q(user_id__in=list(names))
    if me is not None:
        shown |= Q(user_id=me)
    accounts = dict(User.objects.filter(pk__in=list(named)).values_list("pk", "display_name"))
    pictures = {
        picture.user_id: picture.url
        for picture in Avatar.objects.filter(shown, user_id__in=players).only("pk", "user_id")
    }
    return [
        {
            "name": viewer.display_name if player == me else names.get(player) or accounts.get(player, ""),
            "avatar_url": pictures.get(player, ""),
            "profile_id": str(player) if player in names else None,
            "you": player == me,
        }
        for player in players
    ]
