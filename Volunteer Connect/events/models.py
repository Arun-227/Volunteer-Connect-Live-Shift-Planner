"""Event, Zone, Announcement, and AuditLog models."""

from django.conf import settings
from django.db import models


class Event(models.Model):
    """College symposium or campus event requiring coordinated volunteer shifts."""

    class Category(models.TextChoices):
        SYMPOSIUM = "SYMPOSIUM", "Technical Symposium"
        WORKSHOP = "WORKSHOP", "Hands-on Workshop"
        CULTURAL = "CULTURAL", "Cultural Fest"
        SPORTS = "SPORTS", "Sports Meet"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        UPCOMING = "UPCOMING", "Upcoming"
        LIVE = "LIVE", "Live Now"
        COMPLETED = "COMPLETED", "Completed"

    code = models.CharField(max_length=20, unique=True)
    title = models.CharField(max_length=140)
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.SYMPOSIUM,
    )
    venue = models.CharField(max_length=120)
    event_date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.LIVE,
        db_index=True,
    )
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_events",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event_date", "start_time"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="chk_event_valid_window",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} · {self.title}"


class Zone(models.Model):
    """Functional work area within an event (e.g., Registration Counter, Stage Ops)."""

    code = models.CharField(max_length=20, unique=True)
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="zones",
    )
    name = models.CharField(max_length=80)
    location_hint = models.CharField(max_length=100, blank=True)
    accent_color = models.CharField(max_length=16, default="#8B5CF6")
    lead = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="led_zones",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "name"],
                name="uniq_zone_name_per_event",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} · {self.name}"


class Announcement(models.Model):
    """Real-time schedule notices and coordinator alerts for volunteers."""

    class Priority(models.TextChoices):
        INFO = "INFO", "Info"
        SCHEDULE_CHANGE = "SCHEDULE_CHANGE", "Schedule Change"
        URGENT = "URGENT", "Urgent"

    code = models.CharField(max_length=20, unique=True)
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="announcements",
    )
    zone = models.ForeignKey(
        Zone,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="announcements",
    )
    title = models.CharField(max_length=140)
    message = models.TextField()
    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.INFO,
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="announcements",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.code} · {self.title}"


class AuditLog(models.Model):
    """Immutable audit trail of accepted and rejected state transitions (FR-07)."""

    class Result(models.TextChoices):
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        FAILED = "FAILED", "Failed"

    action = models.CharField(max_length=60, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    actor_name = models.CharField(max_length=80)
    actor_role = models.CharField(max_length=30)
    target_type = models.CharField(max_length=40, db_index=True)
    target_id = models.CharField(max_length=40, db_index=True)
    old_state = models.JSONField(default=dict, blank=True)
    new_state = models.JSONField(default=dict, blank=True)
    result = models.CharField(
        max_length=16,
        choices=Result.choices,
        default=Result.ACCEPTED,
        db_index=True,
    )
    reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"[{self.result}] {self.action} by {self.actor_name} on {self.target_type}:{self.target_id}"
