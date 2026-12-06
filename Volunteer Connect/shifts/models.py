"""Shift, Signup, Attendance, and IdempotencyRecord models."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from accounts.models import Volunteer
from events.models import Event, Zone


class Shift(models.Model):
    """Scheduled volunteer duty slot within an Event and Zone."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        FULL = "FULL", "Full"
        OVER_CAPACITY = "OVER_CAPACITY", "Over Capacity"
        CLOSED = "CLOSED", "Closed"

    code = models.CharField(max_length=20, unique=True)
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="shifts",
    )
    zone = models.ForeignKey(
        Zone,
        on_delete=models.CASCADE,
        related_name="shifts",
    )
    title = models.CharField(max_length=120)
    shift_date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    capacity = models.PositiveIntegerField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    notes = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_shifts",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["shift_date", "start_time", "code"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(capacity__gte=1),
                name="chk_shift_min_capacity",
            ),
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="chk_shift_valid_window",
            ),
        ]

    def active_signups_qs(self):
        return self.signups.filter(status__in=[Signup.Status.PENDING, Signup.Status.APPROVED])

    @property
    def active_count(self) -> int:
        return self.active_signups_qs().count()

    @property
    def approved_count(self) -> int:
        return self.signups.filter(status=Signup.Status.APPROVED).count()

    @property
    def pending_count(self) -> int:
        return self.signups.filter(status=Signup.Status.PENDING).count()

    @property
    def checked_in_count(self) -> int:
        return Attendance.objects.filter(
            signup__shift=self,
            signup__status=Signup.Status.APPROVED,
            status__in=[Attendance.Status.CHECKED_IN, Attendance.Status.COMPLETED],
        ).count()

    @property
    def open_seats(self) -> int:
        return max(0, self.capacity - self.active_count)

    @property
    def over_by(self) -> int:
        return max(0, self.active_count - self.capacity)

    def refresh_operational_status(self, save: bool = True) -> str:
        """Recalculate OPEN / FULL / OVER_CAPACITY unless explicitly CLOSED."""
        if self.status != self.Status.CLOSED:
            count = self.active_count
            if count > self.capacity:
                self.status = self.Status.OVER_CAPACITY
            elif count == self.capacity:
                self.status = self.Status.FULL
            else:
                self.status = self.Status.OPEN
            if save:
                self.save(update_fields=["status", "updated_at"])
        return self.status

    def overlaps_with(self, other: "Shift") -> bool:
        return (
            self.shift_date == other.shift_date
            and self.start_time < other.end_time
            and other.start_time < self.end_time
        )

    def __str__(self) -> str:
        return f"{self.code} · {self.title} ({self.start_time:%H:%M}-{self.end_time:%H:%M})"


class Signup(models.Model):
    """Volunteer registration for a shift with unique active-seat constraint."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    code = models.CharField(max_length=24, unique=True)
    shift = models.ForeignKey(
        Shift,
        on_delete=models.CASCADE,
        related_name="signups",
    )
    volunteer = models.ForeignKey(
        Volunteer,
        on_delete=models.CASCADE,
        related_name="signups",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    role_note = models.CharField(max_length=80, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_signups",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["shift", "volunteer"],
                condition=Q(status__in=["PENDING", "APPROVED"]),
                name="uniq_active_signup_per_shift_volunteer",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} · {self.volunteer.user.full_display_name} -> {self.shift.code} ({self.status})"


class Attendance(models.Model):
    """Check-in and completion tracking for approved volunteer signups."""

    class Status(models.TextChoices):
        NOT_CHECKED_IN = "NOT_CHECKED_IN", "Not Checked In"
        CHECKED_IN = "CHECKED_IN", "Checked In"
        COMPLETED = "COMPLETED", "Shift Completed"
        ABSENT = "ABSENT", "Absent"

    signup = models.OneToOneField(
        Signup,
        on_delete=models.CASCADE,
        related_name="attendance",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NOT_CHECKED_IN,
        db_index=True,
    )
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marked_attendances",
    )
    notes = models.CharField(max_length=160, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.signup.code} · {self.status}"


class IdempotencyRecord(models.Model):
    """Stores idempotent request keys so retries/double-clicks do not duplicate mutations."""

    key = models.CharField(max_length=120, unique=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="idempotency_records",
    )
    endpoint = models.CharField(max_length=80)
    response_status = models.PositiveSmallIntegerField(default=200)
    response_payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.endpoint}:{self.key} ({self.response_status})"
