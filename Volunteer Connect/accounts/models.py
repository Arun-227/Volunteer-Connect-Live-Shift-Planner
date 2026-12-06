"""User and Volunteer models for VolunteerConnect - Live Shift Planner."""

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user supporting the four campus volunteer portal roles."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Super Admin"
        ORGANIZER = "ORGANIZER", "Event Organizer"
        ZONE_LEAD = "ZONE_LEAD", "Zone Lead"
        VOLUNTEER = "VOLUNTEER", "Student Volunteer"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.VOLUNTEER,
        db_index=True,
    )
    display_title = models.CharField(max_length=80, blank=True)
    avatar_color = models.CharField(max_length=16, default="#10E09A")

    @property
    def full_display_name(self) -> str:
        full = f"{self.first_name} {self.last_name}".strip()
        return full or self.username.title()

    @property
    def initials(self) -> str:
        name = self.full_display_name
        parts = [p for p in name.split() if p]
        if len(parts) >= 2:
            return f"{parts[0][0]}{parts[1][0]}".upper()
        return name[:2].upper()

    @property
    def is_admin_role(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_organizer_or_above(self) -> bool:
        return self.role in (self.Role.ADMIN, self.Role.ORGANIZER) or self.is_superuser

    @property
    def is_staff_coordinator(self) -> bool:
        return (
            self.role in (self.Role.ADMIN, self.Role.ORGANIZER, self.Role.ZONE_LEAD)
            or self.is_superuser
        )

    def __str__(self) -> str:
        return f"{self.full_display_name} ({self.get_role_display()})"


class Volunteer(models.Model):
    """Synthetic student volunteer roster profile (privacy-safe, no PII)."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="volunteer_profile",
    )
    volunteer_code = models.CharField(max_length=16, unique=True)
    roll_number = models.CharField(max_length=20, unique=True)
    department = models.CharField(max_length=60)
    year_of_study = models.PositiveSmallIntegerField(default=3)
    skill_tag = models.CharField(max_length=60, blank=True)
    availability_note = models.CharField(max_length=120, blank=True)
    is_active_roster = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["volunteer_code"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(year_of_study__gte=1, year_of_study__lte=5),
                name="chk_volunteer_year_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.volunteer_code} · {self.user.full_display_name} ({self.department})"
