from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("programs/", views.ProgramListView.as_view(), name="program_list"),
    path("programs/add/", views.ProgramCreateView.as_view(), name="program_create"),
    path("programs/<int:pk>/edit/", views.ProgramUpdateView.as_view(), name="program_update"),
    path("programs/<int:pk>/delete/", views.ProgramDeleteView.as_view(), name="program_delete"),
    path("courses/", views.CourseListView.as_view(), name="course_list"),
    path("courses/add/", views.CourseCreateView.as_view(), name="course_create"),
    path("courses/<int:pk>/", views.CourseDetailView.as_view(), name="course_detail"),
    path("courses/<int:pk>/edit/", views.CourseUpdateView.as_view(), name="course_update"),
    path("courses/<int:pk>/delete/", views.CourseDeleteView.as_view(), name="course_delete"),
    path("courses/<int:course_pk>/outcomes/add/", views.CourseOutcomeCreateView.as_view(), name="outcome_create"),
    path("outcomes/<int:pk>/edit/", views.CourseOutcomeUpdateView.as_view(), name="outcome_update"),
    path("outcomes/<int:pk>/delete/", views.CourseOutcomeDeleteView.as_view(), name="outcome_delete"),
    path("issuers/", views.IssuerListView.as_view(), name="issuer_list"),
    path("issuers/add/", views.IssuerCreateView.as_view(), name="issuer_create"),
    path("issuers/<int:pk>/edit/", views.IssuerUpdateView.as_view(), name="issuer_update"),
    path("issuers/<int:pk>/delete/", views.IssuerDeleteView.as_view(), name="issuer_delete"),
]
