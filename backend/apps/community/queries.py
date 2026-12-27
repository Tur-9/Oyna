from apps.accounts.capabilities import playing_q
from apps.accounts.models import Role

from .models import Profile


def public_profiles():
    return Profile.objects.filter(is_public=True, player__is_active=True, player__role=Role.PLAYER)


def invitable_profiles():
    """Profiles that can still be found and invited. Names on existing rosters come from public_profiles()."""
    return public_profiles().filter(playing_q("player__"))
