"""Forms for creating and configuring volunteer shifts."""

from django import forms

from events.models import Event, Zone
from shifts.models import Shift


class ShiftForm(forms.ModelForm):
    class Meta:
        model = Shift
        fields = ["event", "zone", "title", "shift_date", "start_time", "end_time", "capacity", "notes"]
        widgets = {
            "event": forms.Select(attrs={"class": "vc-input"}),
            "zone": forms.Select(attrs={"class": "vc-input"}),
            "title": forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. Afternoon Keynote Stage Ops"}),
            "shift_date": forms.DateInput(attrs={"class": "vc-input", "type": "date"}),
            "start_time": forms.TimeInput(attrs={"class": "vc-input", "type": "time"}),
            "end_time": forms.TimeInput(attrs={"class": "vc-input", "type": "time"}),
            "capacity": forms.NumberInput(attrs={"class": "vc-input", "min": 1, "max": 100}),
            "notes": forms.TextInput(attrs={"class": "vc-input", "placeholder": "Brief duty instructions"}),
        }

    def clean(self):
        cleaned = super().clean()
        event = cleaned.get("event")
        zone = cleaned.get("zone")
        start = cleaned.get("start_time")
        end = cleaned.get("end_time")
        cap = cleaned.get("capacity")

        if event and zone and zone.event_id != event.id:
            raise forms.ValidationError("Selected zone does not belong to the selected event.")
        if start and end and end <= start:
            raise forms.ValidationError("Shift end time must be strictly after start time.")
        if cap is not None and cap < 1:
            raise forms.ValidationError("Capacity must be at least 1.")
        return cleaned
