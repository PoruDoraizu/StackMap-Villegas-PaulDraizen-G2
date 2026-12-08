from django.urls import path

from . import views

app_name = "microcredentials"

urlpatterns = [
    path("", views.credential_list, name="list"),
    path("add/", views.credential_create, name="create"),
    path("<int:pk>/", views.credential_detail, name="detail"),
    path("<int:pk>/edit/", views.credential_update, name="update"),
    path("<int:pk>/delete/", views.credential_delete, name="delete"),
    path("<int:pk>/evidence/", views.credential_evidence, name="evidence"),
]
