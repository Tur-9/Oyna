from django.urls import path

from .owner_games import OwnerVenueMatches
from .player_games import GameAction, GameDetail, GameList, GameUnlock, HostedGames
from .views import (
    MatchDetail,
    MatchDiscovery,
    MatchInvite,
    MatchJoin,
    MatchLeave,
    MatchPlace,
    OwnerMatches,
    PaymentDetail,
    PaymentSimulation,
    PlayerParticipations,
)

urlpatterns = [
    path("player-games/", GameList.as_view()),
    path("player-games/<uuid:pk>/", GameDetail.as_view()),
    path("player-games/<uuid:pk>/unlock/", GameUnlock.as_view()),
    path("player-games/<uuid:pk>/<str:action>/", GameAction.as_view()),
    path("me/player-games/", HostedGames.as_view()),
    path("matches/", MatchDiscovery.as_view()),
    path("matches/<uuid:pk>/", MatchDetail.as_view()),
    path("matches/<uuid:pk>/join/", MatchJoin.as_view()),
    path("matches/<uuid:pk>/leave/", MatchLeave.as_view()),
    path("matches/<uuid:pk>/place/", MatchPlace.as_view()),
    path("matches/<uuid:pk>/invite/", MatchInvite.as_view()),
    path("owner/matches/", OwnerMatches.as_view()),
    path("owner/facilities/<uuid:pk>/player-games/", OwnerVenueMatches.as_view()),
    path("me/participations/", PlayerParticipations.as_view()),
    path("payments/<uuid:pk>/", PaymentDetail.as_view()),
    path("payments/<uuid:pk>/simulate/", PaymentSimulation.as_view()),
]
