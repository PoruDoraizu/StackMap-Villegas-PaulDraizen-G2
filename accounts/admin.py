from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class StackMapUserAdmin(UserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "role", "is_active")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("username", "email", "first_name", "last_name", "student_number")
    fieldsets = UserAdmin.fieldsets + (
        ("STACKMAP", {"fields": ("role", "student_number", "contact_number", "profile_photo")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("STACKMAP", {"fields": ("email", "first_name", "last_name", "role", "student_number")}),
    )
