"""Forms for creating Symposium Events, Work Zones, and Announcements."""

from django import forms

from accounts.models import User
from events.models import Announcement, Event, Zone


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ["title", "category", "venue", "event_date", "start_time", "end_time", "status", "description"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. TechNova 2026 Symposium"}),
            "category": forms.Select(attrs={"class": "vc-input"}),
            "venue": forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. Main Auditorium & CS Block"}),
            "event_date": forms.DateInput(attrs={"class": "vc-input", "type": "date"}),
            "start_time": forms.TimeInput(attrs={"class": "vc-input", "type": "time"}),
            "end_time": forms.TimeInput(attrs={"class": "vc-input", "type": "time"}),
            "status": forms.Select(attrs={"class": "vc-input"}),
            "description": forms.Textarea(attrs={"class": "vc-input", "rows": 2, "placeholder": "Brief event scope..."}),
        }

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_time")
        end = cleaned.get("end_time")
        if start and end and end <= start:
            raise forms.ValidationError("Event end time must be after start time.")
        return cleaned


class ZoneForm(forms.ModelForm):
    class Meta:
        model = Zone
        fields = ["event", "name", "location_hint", "accent_color", "lead"]
        widgets = {
            "event": forms.Select(attrs={"class": "vc-input"}),
            "name": forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. Registration Counter"}),
            "location_hint": forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. Auditorium Foyer"}),
            "accent_color": forms.Select(
                choices=[
                    ("#10E09A", "Mint Emerald"),
                    ("#8B5CF6", "Symposium Violet"),
                    ("#FF6B4A", "Coral Alert"),
                    ("#38BDF8", "Sky Cyan"),
                    ("#F59E0B", "Amber Gold"),
                ],
                attrs={"class": "vc-input"},
            ),
            "lead": forms.Select(attrs={"class": "vc-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lead"].queryset = User.objects.filter(
            role__in=[User.Role.ZONE_LEAD, User.Role.ORGANIZER, User.Role.ADMIN],
            is_active=True,
        ).order_by("first_name")


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ["event", "zone", "priority", "title", "message"]
        widgets = {
            "event": forms.Select(attrs={"class": "vc-input"}),
            "zone": forms.Select(attrs={"class": "vc-input"}),
            "priority": forms.Select(attrs={"class": "vc-input"}),
            "title": forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. Gate 2 Registration Shift Extended"}),
            "message": forms.Textarea(attrs={"class": "vc-input", "rows": 3, "placeholder": "Schedule update details..."}),
        }
