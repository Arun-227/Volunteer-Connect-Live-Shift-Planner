from django.contrib import admin

from shifts.models import Attendance, IdempotencyRecord, Shift, Signup


@admin.register(Shift)
class ShiftAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "event", "zone", "shift_date", "start_time", "end_time", "capacity", "status")
    list_filter = ("status", "event", "zone", "shift_date")
    search_fields = ("code", "title")


@admin.register(Signup)
class SignupAdmin(admin.ModelAdmin):
    list_display = ("code", "shift", "volunteer", "status", "reviewed_by", "created_at")
    list_filter = ("status", "shift__event", "shift__zone")
    search_fields = ("code", "volunteer__volunteer_code", "volunteer__user__first_name", "shift__code")


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("signup", "status", "checked_in_at", "marked_by")
    list_filter = ("status",)


@admin.register(IdempotencyRecord)
class IdempotencyRecordAdmin(admin.ModelAdmin):
    list_display = ("endpoint", "key", "actor", "response_status", "created_at")
