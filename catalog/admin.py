from django.contrib import admin

from .models import Course, CourseOutcome, CredentialIssuer, Program


@admin.register(Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active")
    search_fields = ("code", "name")


class CourseOutcomeInline(admin.TabularInline):
    model = CourseOutcome
    extra = 0


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "program", "units", "accepts_equivalency", "is_active")
    list_filter = ("program", "accepts_equivalency", "is_active")
    search_fields = ("code", "title")
    inlines = [CourseOutcomeInline]


@admin.register(CredentialIssuer)
class CredentialIssuerAdmin(admin.ModelAdmin):
    list_display = ("name", "issuer_type", "is_active")
    list_filter = ("issuer_type", "is_active")
    search_fields = ("name",)
