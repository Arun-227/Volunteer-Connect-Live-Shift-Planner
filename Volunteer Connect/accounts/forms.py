"""Forms for authentication and synthetic volunteer roster management."""

from django import forms

from accounts.models import User, Volunteer


class LoginForm(forms.Form):
    username = forms.CharField(
        max_length=60,
        widget=forms.TextInput(
            attrs={
                "class": "vc-input",
                "placeholder": "Enter username (e.g. arun, ravi, rekha)",
                "autocomplete": "username",
            }
        ),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                "class": "vc-input",
                "placeholder": "Enter password",
                "autocomplete": "current-password",
            }
        ),
    )


class VolunteerCreateForm(forms.Form):
    username = forms.SlugField(
        max_length=40,
        widget=forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. meena"}),
    )
    first_name = forms.CharField(
        max_length=60,
        widget=forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. Meena"}),
    )
    last_name = forms.CharField(
        max_length=60,
        required=False,
        widget=forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. Sundar"}),
    )
    roll_number = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. 24CSE018"}),
    )
    department = forms.ChoiceField(
        choices=[
            ("CSE", "Computer Science (CSE)"),
            ("IT", "Information Technology (IT)"),
            ("ECE", "Electronics & Comm (ECE)"),
            ("AI & DS", "AI & Data Science"),
            ("EEE", "Electrical (EEE)"),
            ("MECH", "Mechanical (MECH)"),
        ],
        widget=forms.Select(attrs={"class": "vc-input"}),
    )
    year_of_study = forms.IntegerField(
        min_value=1,
        max_value=5,
        initial=3,
        widget=forms.NumberInput(attrs={"class": "vc-input"}),
    )
    skill_tag = forms.CharField(
        max_length=60,
        required=False,
        widget=forms.TextInput(attrs={"class": "vc-input", "placeholder": "e.g. Desk & Check-In"}),
    )
    password = forms.CharField(
        min_length=6,
        initial="campus2026",
        widget=forms.PasswordInput(attrs={"class": "vc-input"}),
    )

    def clean_username(self):
        username = self.cleaned_data["username"].lower()
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username

    def clean_roll_number(self):
        roll = self.cleaned_data["roll_number"].strip().upper()
        if Volunteer.objects.filter(roll_number=roll).exists():
            raise forms.ValidationError("A volunteer with this roll number already exists.")
        return roll
