from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from accounts.models import User, Volunteer


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "first_name", "role", "display_title", "is_active")
    list_filter = ("role", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("VolunteerConnect Role", {"fields": ("role", "display_title", "avatar_color")}),
    )


@admin.register(Volunteer)
class VolunteerAdmin(admin.ModelAdmin):
    list_display = ("volunteer_code", "user", "roll_number", "department", "year_of_study", "is_active_roster")
    list_filter = ("department", "year_of_study", "is_active_roster")
    search_fields = ("volunteer_code", "roll_number", "user__username", "user__first_name")
