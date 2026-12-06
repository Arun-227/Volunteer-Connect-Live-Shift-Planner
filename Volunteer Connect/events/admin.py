from django.contrib import admin

from events.models import Announcement, AuditLog, Event, Zone


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "category", "event_date", "status", "venue")
    list_filter = ("status", "category", "event_date")
    search_fields = ("code", "title", "venue")


@admin.register(Zone)
class ZoneAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "event", "lead", "location_hint")
    list_filter = ("event",)
    search_fields = ("code", "name")


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "event", "priority", "posted_by", "created_at")
    list_filter = ("priority", "event")
    search_fields = ("code", "title", "message")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "actor_name", "actor_role", "target_type", "target_id", "result")
    list_filter = ("result", "target_type", "action")
    search_fields = ("actor_name", "target_id", "reason")
    readonly_fields = (
        "action",
        "actor",
        "actor_name",
        "actor_role",
        "target_type",
        "target_id",
        "old_state",
        "new_state",
        "result",
        "reason",
        "created_at",
    )
