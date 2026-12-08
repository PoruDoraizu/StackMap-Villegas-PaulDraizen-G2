from django.urls import path

from . import views

app_name = "equivalency"

urlpatterns = [
    path("", views.request_list, name="list"),
    path("new/", views.request_create, name="create"),
    path("<int:pk>/", views.request_detail, name="detail"),
    path("<int:pk>/edit/", views.request_update, name="update"),
    path("<int:pk>/delete/", views.request_delete, name="delete"),
    path("<int:pk>/start-review/", views.start_review, name="start_review"),
    path("<int:pk>/mappings/add/", views.mapping_create, name="mapping_create"),
    path("<int:pk>/decision/", views.record_decision, name="decide"),
    path("mappings/<int:pk>/edit/", views.mapping_update, name="mapping_update"),
    path("mappings/<int:pk>/delete/", views.mapping_delete, name="mapping_delete"),
]
