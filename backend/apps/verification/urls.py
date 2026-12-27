from django.urls import path

from . import views

urlpatterns = [
    path("verification/requests/", views.MyRequests.as_view()),
    path("verification/requests/<uuid:pk>/documents/", views.MyDocuments.as_view()),
    path("verification/requests/<uuid:pk>/documents/<uuid:document>/", views.MyDocument.as_view()),
    path("admin/verification/", views.AdminRequests.as_view()),
    path("admin/verification/<uuid:pk>/", views.AdminRequest.as_view()),
    path("admin/verification/<uuid:pk>/decision/", views.AdminDecision.as_view()),
    path("admin/verification/<uuid:pk>/documents/<uuid:document>/", views.AdminDocument.as_view()),
]
