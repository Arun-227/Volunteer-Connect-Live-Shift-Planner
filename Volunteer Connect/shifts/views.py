"""Views and live JSON endpoints for Shift Planner, Counter Wallboard, Approvals & Actions."""

import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User, Volunteer
from events.models import Announcement, AuditLog, Event, Zone
from events.services import record_audit
from events.views import build_event_telemetry
from shifts.forms import ShiftForm
from shifts.models import Attendance, Shift, Signup
from shifts.services import (
    can_manage_zone,
    mark_attendance,
    register_volunteer_for_shift,
    review_signup,
    update_shift_capacity,
    withdraw_signup,
)


def _wants_json(request) -> bool:
    accept = request.headers.get("Accept", "")
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in accept
    )


def _compute_timeline_bounds(shift: Shift):
    """Map shift window onto a 07:00-20:00 (780 min) symposium timeline strip."""
    day_start_min = 7 * 60
    day_span_min = 13 * 60
    s_min = shift.start_time.hour * 60 + shift.start_time.minute
    e_min = shift.end_time.hour * 60 + shift.end_time.minute
    left = max(0, min(95, ((s_min - day_start_min) / day_span_min) * 100))
    width = max(8, min(100 - left, ((e_min - s_min) / day_span_min) * 100))
    return round(left, 1), round(width, 1)


@login_required
def planner_view(request):
    """Interactive Live Shift Planner with timeline strip, search/filters, and capacity controls."""
    event_id = request.GET.get("event", "").strip()
    zone_id = request.GET.get("zone", "").strip()
    status_filter = request.GET.get("status", "").strip()
    q = request.GET.get("q", "").strip()

    shifts_qs = (
        Shift.objects.select_related("event", "zone", "zone__lead")
        .prefetch_related("signups__volunteer__user", "signups__attendance")
        .order_by("shift_date", "start_time", "code")
    )
    if event_id.isdigit():
        shifts_qs = shifts_qs.filter(event_id=int(event_id))
    if zone_id.isdigit():
        shifts_qs = shifts_qs.filter(zone_id=int(zone_id))
    if status_filter:
        shifts_qs = shifts_qs.filter(status=status_filter)
    if q:
        shifts_qs = shifts_qs.filter(
            Q(code__icontains=q)
            | Q(title__icontains=q)
            | Q(zone__name__icontains=q)
            | Q(event__title__icontains=q)
        )

    my_volunteer = getattr(request.user, "volunteer_profile", None)
    my_active_by_shift = {}
    my_active_windows = []
    if my_volunteer:
        for sg in Signup.objects.select_related("shift").filter(
            volunteer=my_volunteer,
            status__in=[Signup.Status.PENDING, Signup.Status.APPROVED],
        ):
            my_active_by_shift[sg.shift_id] = sg
            my_active_windows.append(sg.shift)

    enriched_shifts = []
    for sh in shifts_qs:
        active_signups = [
            s for s in sh.signups.all()
            if s.status in (Signup.Status.PENDING, Signup.Status.APPROVED)
        ]
        my_signup = my_active_by_shift.get(sh.id)
        has_conflict = False
        conflict_with = None
        if my_volunteer and not my_signup:
            for held in my_active_windows:
                if sh.overlaps_with(held):
                    has_conflict = True
                    conflict_with = held
                    break
        left_pct, width_pct = _compute_timeline_bounds(sh)
        enriched_shifts.append(
            {
                "shift": sh,
                "active_signups": active_signups,
                "active_count": len(active_signups),
                "open_seats": max(0, sh.capacity - len(active_signups)),
                "over_by": max(0, len(active_signups) - sh.capacity),
                "fill_pct": min(100, int((len(active_signups) / sh.capacity) * 100)) if sh.capacity else 0,
                "my_signup": my_signup,
                "has_conflict": has_conflict,
                "conflict_with": conflict_with,
                "can_manage": can_manage_zone(request.user, sh.zone),
                "left_pct": left_pct,
                "width_pct": width_pct,
            }
        )

    events = Event.objects.all()
    zones = Zone.objects.select_related("event").all()
    volunteers = Volunteer.objects.select_related("user").filter(is_active_roster=True)
    shift_form = ShiftForm()

    return render(
        request,
        "shifts/planner.html",
        {
            "shift_cards": enriched_shifts,
            "events": events,
            "zones": zones,
            "volunteers": volunteers,
            "shift_form": shift_form,
            "selected_event": event_id,
            "selected_zone": zone_id,
            "selected_status": status_filter,
            "q": q,
            "status_choices": Shift.Status.choices,
            "new_token": uuid.uuid4().hex,
        },
    )


@login_required
def live_counter_view(request):
    """Dedicated Live Volunteer Counter wallboard showing real-time event occupancy."""
    event_id = request.GET.get("event", "").strip()
    selected_event = None
    if event_id.isdigit():
        selected_event = Event.objects.filter(pk=int(event_id)).first()

    telemetry = build_event_telemetry(selected_event)
    active_event = telemetry["active_event"]

    shifts_qs = Shift.objects.select_related("zone", "event").prefetch_related(
        "signups__volunteer__user", "signups__attendance"
    )
    if active_event:
        shifts_qs = shifts_qs.filter(event=active_event)

    checked_in_roster = (
        Attendance.objects.select_related("signup__volunteer__user", "signup__shift__zone")
        .filter(
            signup__status=Signup.Status.APPROVED,
            status__in=[Attendance.Status.CHECKED_IN, Attendance.Status.COMPLETED],
        )
        .order_by("-checked_in_at")
    )
    if active_event:
        checked_in_roster = checked_in_roster.filter(signup__shift__event=active_event)
    checked_in_roster = checked_in_roster[:12]

    return render(
        request,
        "shifts/counter.html",
        {
            "all_events": Event.objects.all(),
            "active_event": active_event,
            "totals": telemetry["totals"],
            "zone_metrics": telemetry["zone_metrics"],
            "shifts": shifts_qs,
            "checked_in_roster": checked_in_roster,
        },
    )


@login_required
def approvals_view(request):
    """Coordinator-only Approvals & Attendance Check-In Desk (403 for Volunteers)."""
    if not request.user.is_staff_coordinator:
        record_audit(
            action="AUTH_DENIED",
            actor=request.user,
            target_type="Page",
            target_id="/approvals/",
            result=AuditLog.Result.REJECTED,
            reason="Student volunteer attempted to open coordinator approvals & attendance desk.",
        )
        return HttpResponseForbidden(
            render(
                request,
                "403.html",
                {"reason": "Permission denied: the Approvals & Check-In Desk is restricted to Arun, Organizers, and Zone Leads."},
            )
        )

    zone_filter = request.GET.get("zone", "").strip()
    q = request.GET.get("q", "").strip()

    pending_qs = Signup.objects.select_related(
        "shift", "shift__event", "shift__zone", "volunteer", "volunteer__user"
    ).filter(status=Signup.Status.PENDING)

    approved_qs = Signup.objects.select_related(
        "shift", "shift__event", "shift__zone", "volunteer", "volunteer__user", "attendance"
    ).filter(status=Signup.Status.APPROVED)

    if request.user.role == User.Role.ZONE_LEAD:
        pending_qs = pending_qs.filter(shift__zone__lead=request.user)
        approved_qs = approved_qs.filter(shift__zone__lead=request.user)

    if zone_filter.isdigit():
        pending_qs = pending_qs.filter(shift__zone_id=int(zone_filter))
        approved_qs = approved_qs.filter(shift__zone_id=int(zone_filter))

    if q:
        search_q = (
            Q(code__icontains=q)
            | Q(volunteer__user__first_name__icontains=q)
            | Q(volunteer__roll_number__icontains=q)
            | Q(shift__code__icontains=q)
            | Q(shift__title__icontains=q)
        )
        pending_qs = pending_qs.filter(search_q)
        approved_qs = approved_qs.filter(search_q)

    zones = Zone.objects.all()
    if request.user.role == User.Role.ZONE_LEAD:
        zones = zones.filter(lead=request.user)

    return render(
        request,
        "shifts/approvals.html",
        {
            "pending_signups": pending_qs.order_by("created_at"),
            "approved_signups": approved_qs.order_by("shift__start_time", "volunteer__volunteer_code"),
            "zones": zones,
            "selected_zone": zone_filter,
            "q": q,
        },
    )


@login_required
@require_POST
def create_shift_view(request):
    """Create a new shift (Organizers, Admin, or Zone Lead for own zone)."""
    if not request.user.is_staff_coordinator:
        record_audit(
            action="AUTH_DENIED",
            actor=request.user,
            target_type="Shift",
            target_id="CREATE",
            result=AuditLog.Result.REJECTED,
            reason="Volunteer attempted to create a shift.",
        )
        return HttpResponseForbidden(
            render(
                request,
                "403.html",
                {"reason": "Only Arun, Event Organizers, or Zone Leads can publish new shifts."},
            )
        )

    form = ShiftForm(request.POST)
    if form.is_valid():
        zone = form.cleaned_data["zone"]
        if not can_manage_zone(request.user, zone):
            record_audit(
                action="AUTH_DENIED",
                actor=request.user,
                target_type="Shift",
                target_id=zone.code,
                result=AuditLog.Result.REJECTED,
                reason="Zone Lead attempted to create a shift outside their assigned zone.",
            )
            return HttpResponseForbidden(
                render(
                    request,
                    "403.html",
                    {"reason": f"You are not the Zone Lead for {zone.name}."},
                )
            )
        shift = form.save(commit=False)
        shift.code = f"SHF-{uuid.uuid4().hex[:4].upper()}"
        shift.created_by = request.user
        shift.status = Shift.Status.OPEN
        shift.save()
        record_audit(
            action="SHIFT_CREATED",
            actor=request.user,
            target_type="Shift",
            target_id=shift.code,
            new_state={
                "title": shift.title,
                "zone": shift.zone.code,
                "capacity": shift.capacity,
                "window": f"{shift.start_time:%H:%M}-{shift.end_time:%H:%M}",
            },
            result=AuditLog.Result.ACCEPTED,
            reason="Published new volunteer shift",
        )
        messages.success(request, f"Published shift {shift.code} · {shift.title} ({shift.capacity} seats).")
    else:
        err_text = "; ".join(
            f"{field}: {', '.join(errs)}" for field, errs in form.errors.items()
        )
        messages.error(request, f"Could not create shift: {err_text}")
    return redirect("shifts:planner")


@login_required
@require_POST
def signup_action_view(request, shift_id: int):
    """Handle student self-registration or coordinator assignment to a shift."""
    vol_id_raw = request.POST.get("volunteer_id", "").strip()
    volunteer_id = int(vol_id_raw) if vol_id_raw.isdigit() else None
    role_note = request.POST.get("role_note", "")
    auto_approve = request.POST.get("auto_approve") == "1"
    idempotency_key = request.POST.get("idempotency_key") or request.headers.get("Idempotency-Key")

    result = register_volunteer_for_shift(
        actor=request.user,
        shift_id=shift_id,
        volunteer_id=volunteer_id,
        role_note=role_note,
        auto_approve=auto_approve,
        idempotency_key=idempotency_key,
    )

    if _wants_json(request):
        return JsonResponse(
            {
                "ok": result.ok,
                "code": result.code,
                "message": result.message,
                "data": result.data,
            },
            status=result.status_code,
        )

    if result.status_code == 403:
        return HttpResponseForbidden(render(request, "403.html", {"reason": result.message}))

    if result.ok:
        messages.success(request, result.message)
    else:
        messages.error(request, result.message)
    return redirect(request.POST.get("next") or "shifts:planner")


@login_required
@require_POST
def review_signup_action_view(request, signup_id: int):
    """Approve or reject a volunteer signup."""
    decision = request.POST.get("decision", "APPROVE")
    reason = request.POST.get("reason", "")
    idempotency_key = request.POST.get("idempotency_key") or request.headers.get("Idempotency-Key")

    result = review_signup(
        actor=request.user,
        signup_id=signup_id,
        decision=decision,
        reason=reason,
        idempotency_key=idempotency_key,
    )

    if _wants_json(request):
        return JsonResponse(
            {"ok": result.ok, "code": result.code, "message": result.message, "data": result.data},
            status=result.status_code,
        )

    if result.status_code == 403:
        return HttpResponseForbidden(render(request, "403.html", {"reason": result.message}))

    if result.ok:
        messages.success(request, result.message)
    else:
        messages.error(request, result.message)
    return redirect(request.POST.get("next") or "shifts:approvals")


@login_required
@require_POST
def withdraw_signup_action_view(request, signup_id: int):
    """Withdraw an active signup and free up the seat."""
    idempotency_key = request.POST.get("idempotency_key") or request.headers.get("Idempotency-Key")
    result = withdraw_signup(
        actor=request.user,
        signup_id=signup_id,
        idempotency_key=idempotency_key,
    )

    if _wants_json(request):
        return JsonResponse(
            {"ok": result.ok, "code": result.code, "message": result.message, "data": result.data},
            status=result.status_code,
        )

    if result.status_code == 403:
        return HttpResponseForbidden(render(request, "403.html", {"reason": result.message}))

    if result.ok:
        messages.success(request, result.message)
    else:
        messages.error(request, result.message)
    return redirect(request.POST.get("next") or "shifts:planner")


@login_required
@require_POST
def update_capacity_action_view(request, shift_id: int):
    """Update shift capacity mid-session while preserving audit logs."""
    cap_raw = request.POST.get("capacity", "").strip()
    reason = request.POST.get("reason", "")
    idempotency_key = request.POST.get("idempotency_key") or request.headers.get("Idempotency-Key")

    if not cap_raw.isdigit():
        msg = "Capacity must be a positive integer."
        if _wants_json(request):
            return JsonResponse({"ok": False, "code": "INVALID_CAPACITY", "message": msg}, status=400)
        messages.error(request, msg)
        return redirect("shifts:planner")

    result = update_shift_capacity(
        actor=request.user,
        shift_id=shift_id,
        new_capacity=int(cap_raw),
        reason=reason,
        idempotency_key=idempotency_key,
    )

    if _wants_json(request):
        return JsonResponse(
            {"ok": result.ok, "code": result.code, "message": result.message, "data": result.data},
            status=result.status_code,
        )

    if result.status_code == 403:
        return HttpResponseForbidden(render(request, "403.html", {"reason": result.message}))

    if result.ok:
        if result.data.get("over_by", 0) > 0:
            messages.warning(request, result.message)
        else:
            messages.success(request, result.message)
    else:
        messages.error(request, result.message)
    return redirect(request.POST.get("next") or "shifts:planner")


@login_required
@require_POST
def mark_attendance_action_view(request, signup_id: int):
    """Check in / complete / mark absent an approved volunteer."""
    new_status = request.POST.get("attendance_status", Attendance.Status.CHECKED_IN)
    notes = request.POST.get("notes", "")
    result = mark_attendance(
        actor=request.user,
        signup_id=signup_id,
        new_status=new_status,
        notes=notes,
    )

    if _wants_json(request):
        return JsonResponse(
            {"ok": result.ok, "code": result.code, "message": result.message, "data": result.data},
            status=result.status_code,
        )

    if result.status_code == 403:
        return HttpResponseForbidden(render(request, "403.html", {"reason": result.message}))

    if result.ok:
        messages.success(request, result.message)
    else:
        messages.error(request, result.message)
    return redirect(request.POST.get("next") or "shifts:approvals")


@login_required
def api_live_snapshot_view(request):
    """Real-time JSON telemetry feed consumed by two-browser polling."""
    event_id = request.GET.get("event", "").strip()
    selected_event = None
    if event_id.isdigit():
        selected_event = Event.objects.filter(pk=int(event_id)).first()

    telemetry = build_event_telemetry(selected_event)
    active_event = telemetry["active_event"]

    shifts_qs = Shift.objects.select_related("zone", "event").prefetch_related("signups")
    if active_event:
        shifts_qs = shifts_qs.filter(event=active_event)

    shift_rows = []
    for sh in shifts_qs:
        active_cnt = sum(
            1 for s in sh.signups.all() if s.status in (Signup.Status.PENDING, Signup.Status.APPROVED)
        )
        approved_cnt = sum(1 for s in sh.signups.all() if s.status == Signup.Status.APPROVED)
        shift_rows.append(
            {
                "id": sh.id,
                "code": sh.code,
                "title": sh.title,
                "zone_name": sh.zone.name,
                "zone_code": sh.zone.code,
                "start_time": sh.start_time.strftime("%H:%M"),
                "end_time": sh.end_time.strftime("%H:%M"),
                "capacity": sh.capacity,
                "active_count": active_cnt,
                "approved_count": approved_cnt,
                "open_seats": max(0, sh.capacity - active_cnt),
                "over_by": max(0, active_cnt - sh.capacity),
                "status": sh.status,
                "version": sh.version,
            }
        )

    recent_announcements = [
        {
            "code": a.code,
            "title": a.title,
            "priority": a.priority,
            "posted_by": a.posted_by.full_display_name,
            "created_at": timezone.localtime(a.created_at).strftime("%H:%M:%S"),
        }
        for a in Announcement.objects.select_related("posted_by")[:4]
    ]

    audit_qs = AuditLog.objects.all() if request.user.is_staff_coordinator else AuditLog.objects.filter(actor=request.user)
    recent_audit = [
        {
            "action": log.action,
            "actor_name": log.actor_name,
            "actor_role": log.actor_role,
            "target_id": log.target_id,
            "result": log.result,
            "reason": log.reason,
            "time": timezone.localtime(log.created_at).strftime("%H:%M:%S"),
        }
        for log in audit_qs[:6]
    ]

    now = timezone.localtime()
    return JsonResponse(
        {
            "ok": True,
            "server_time": now.strftime("%H:%M:%S"),
            "server_iso": now.isoformat(),
            "event": (
                {
                    "id": active_event.id,
                    "code": active_event.code,
                    "title": active_event.title,
                    "status": active_event.status,
                }
                if active_event
                else None
            ),
            "totals": telemetry["totals"],
            "zones": telemetry["zone_metrics"],
            "shifts": shift_rows,
            "announcements": recent_announcements,
            "recent_audit": recent_audit,
        }
    )


def api_health_view(request):
    """Lightweight ping endpoint to verify server connectivity."""
    now = timezone.localtime()
    return JsonResponse({"ok": True, "server_time": now.strftime("%H:%M:%S")})
