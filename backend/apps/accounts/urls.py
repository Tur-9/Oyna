from django.urls import path

from .avatars import OwnAvatar, avatar_image
from .views import CsrfView, LoginView, LogoutView, MeView, PasswordView, RegisterView

urlpatterns = [
    path("csrf/", CsrfView.as_view()),
    path("register/", RegisterView.as_view()),
    path("login/", LoginView.as_view()),
    path("logout/", LogoutView.as_view()),
    path("me/", MeView.as_view()),
    path("password/", PasswordView.as_view()),
    path("avatar/", OwnAvatar.as_view()),
    path("avatars/<uuid:pk>/", avatar_image),
]
