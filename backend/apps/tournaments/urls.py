from django.urls import path

from .views import OrganizerTournaments, OwnerTournaments, TournamentAction, TournamentDetail, TournamentList

urlpatterns = [
    path("tournaments/", TournamentList.as_view()),
    path("tournaments/<uuid:pk>/", TournamentDetail.as_view()),
    path("tournaments/<uuid:pk>/<str:action>/", TournamentAction.as_view()),
    path("organizer/tournaments/", OrganizerTournaments.as_view()),
    path("owner/tournaments/", OwnerTournaments.as_view()),
]
