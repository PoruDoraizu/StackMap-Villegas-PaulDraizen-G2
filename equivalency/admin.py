from django.contrib import admin

from .models import EquivalencyRequest, OutcomeMapping, RequestActivity


class OutcomeMappingInline(admin.TabularInline):
    model = OutcomeMapping
    extra = 0


class RequestActivityInline(admin.TabularInline):
    model = RequestActivity
    extra = 0
    can_delete = False
    readonly_fields = ("actor", "action", "from_status", "to_status", "details", "created_at")


@admin.register(EquivalencyRequest)
class EquivalencyRequestAdmin(admin.ModelAdmin):
    list_display = ("__str__", "student", "microcredential", "course", "status", "evaluator", "submitted_at")
    list_filter = ("status", "course__program", "course")
    search_fields = ("student__username", "student__last_name", "microcredential__title", "course__code")
    inlines = [OutcomeMappingInline, RequestActivityInline]
