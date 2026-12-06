"""Views for login, logout, and the campus volunteer roster."""

import uuid

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.forms import LoginForm, VolunteerCreateForm
from accounts.models import User, Volunteer
from events.models import AuditLog
from events.services import record_audit
from shifts.models import Signup


def login_view(request):
    """Role-based entry screen with real Django auth + demo persona quick-fill."""
    if request.user.is_authenticated:
        return redirect("events:dashboard")

    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip().lower()
        password = form.cleaned_data["password"]
        user = authenticate(request, username=username, password=password)
        if user is not None and user.is_active:
            login(request, user)
            record_audit(
                action="USER_LOGIN",
                actor=user,
                target_type="User",
                target_id=user.username,
                new_state={"role": user.role},
                result=AuditLog.Result.ACCEPTED,
                reason="Authenticated into VolunteerConnect Command Center",
            )
            messages.success(request, f"Welcome back, {user.full_display_name} ({user.get_role_display()}).")
            next_url = request.GET.get("next") or request.POST.get("next")
            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            return redirect("events:dashboard")
        messages.error(request, "Invalid username or password. Check the demo roster credentials below.")

    demo_accounts = User.objects.filter(is_active=True).order_by(
        # Order Arun (ADMIN) -> Organizers -> Zone Leads -> Volunteers
        "role",
        "id",
    )
    # Explicit priority ordering so Arun is always first
    role_priority = {
        User.Role.ADMIN: 0,
        User.Role.ORGANIZER: 1,
        User.Role.ZONE_LEAD: 2,
        User.Role.VOLUNTEER: 3,
    }
    sorted_accounts = sorted(demo_accounts, key=lambda u: (role_priority.get(u.role, 9), u.id))

    return render(
        request,
        "accounts/login.html",
        {
            "form": form,
            "demo_accounts": sorted_accounts,
        },
    )


@require_POST
def logout_view(request):
    """CSRF-protected POST logout."""
    if request.user.is_authenticated:
        record_audit(
            action="USER_LOGOUT",
            actor=request.user,
            target_type="User",
            target_id=request.user.username,
            result=AuditLog.Result.ACCEPTED,
            reason="Signed out cleanly",
        )
    logout(request)
    messages.info(request, "You have signed out of VolunteerConnect.")
    return redirect("accounts:login")


@login_required
def volunteer_roster_view(request):
    """View campus leadership hierarchy and student volunteer roster with server-side filters."""
    if request.method == "POST":
        if not request.user.is_organizer_or_above:
            record_audit(
                action="AUTH_DENIED",
                actor=request.user,
                target_type="Volunteer",
                target_id="NEW",
                result=AuditLog.Result.REJECTED,
                reason="Unauthorized attempt to add a student volunteer.",
            )
            return HttpResponseForbidden(
                render(
                    request,
                    "403.html",
                    {"reason": "Only Arun (Super Admin) or Event Organizers can enroll new student volunteers."},
                )
            )
        create_form = VolunteerCreateForm(request.POST)
        if create_form.is_valid():
            data = create_form.cleaned_data
            with transaction.atomic():
                new_user = User.objects.create_user(
                    username=data["username"],
                    password=data["password"],
                    first_name=data["first_name"],
                    last_name=data["last_name"],
                    role=User.Role.VOLUNTEER,
                    display_title="Student Volunteer",
                    avatar_color="#10E09A",
                )
                vol_code = f"VOL-{new_user.id:03d}-{uuid.uuid4().hex[:2].upper()}"
                vol = Volunteer.objects.create(
                    user=new_user,
                    volunteer_code=vol_code,
                    roll_number=data["roll_number"],
                    department=data["department"],
                    year_of_study=data["year_of_study"],
                    skill_tag=data["skill_tag"] or "General Support",
                )
                record_audit(
                    action="VOLUNTEER_CREATED",
                    actor=request.user,
                    target_type="Volunteer",
                    target_id=vol.volunteer_code,
                    new_state={"username": new_user.username, "department": vol.department},
                    result=AuditLog.Result.ACCEPTED,
                    reason="Enrolled synthetic student volunteer",
                )
            messages.success(request, f"Enrolled {new_user.full_display_name} ({vol.volunteer_code}).")
            return redirect("accounts:roster")
        messages.error(request, "Could not enroll volunteer. Please fix the highlighted fields.")
    else:
        create_form = VolunteerCreateForm()

    q = request.GET.get("q", "").strip()
    dept = request.GET.get("department", "").strip()
    year = request.GET.get("year", "").strip()

    coordinators = User.objects.filter(
        role__in=[User.Role.ADMIN, User.Role.ORGANIZER, User.Role.ZONE_LEAD],
        is_active=True,
    ).prefetch_related("led_zones")
    role_priority = {User.Role.ADMIN: 0, User.Role.ORGANIZER: 1, User.Role.ZONE_LEAD: 2}
    coordinators = sorted(coordinators, key=lambda u: (role_priority.get(u.role, 9), u.id))

    volunteers = Volunteer.objects.select_related("user").annotate(
        approved_shifts_count=Count(
            "signups",
            filter=Q(signups__status=Signup.Status.APPROVED),
        ),
        pending_shifts_count=Count(
            "signups",
            filter=Q(signups__status=Signup.Status.PENDING),
        ),
    )

    if q:
        volunteers = volunteers.filter(
            Q(volunteer_code__icontains=q)
            | Q(roll_number__icontains=q)
            | Q(user__first_name__icontains=q)
            | Q(user__last_name__icontains=q)
            | Q(user__username__icontains=q)
            | Q(skill_tag__icontains=q)
        )
    if dept:
        volunteers = volunteers.filter(department=dept)
    if year.isdigit():
        volunteers = volunteers.filter(year_of_study=int(year))

    departments = (
        Volunteer.objects.order_by("department")
        .values_list("department", flat=True)
        .distinct()
    )

    return render(
        request,
        "accounts/roster.html",
        {
            "coordinators": coordinators,
            "volunteers": volunteers,
            "departments": departments,
            "create_form": create_form,
            "q": q,
            "selected_dept": dept,
            "selected_year": year,
        },
    )
