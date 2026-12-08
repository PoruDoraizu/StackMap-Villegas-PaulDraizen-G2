from django.contrib import admin

from .models import CredentialOutcome, Microcredential


class CredentialOutcomeInline(admin.TabularInline):
    model = CredentialOutcome
    extra = 0


@admin.register(Microcredential)
class MicrocredentialAdmin(admin.ModelAdmin):
    list_display = ("title", "student", "issuer", "completion_date")
    list_filter = ("issuer",)
    search_fields = ("title", "student__username", "student__last_name", "issuer__name")
    inlines = [CredentialOutcomeInline]
