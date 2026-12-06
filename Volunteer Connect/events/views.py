"""Views for Command Center Dashboard, Events, Zones, Announcements, and Audit Log."""

import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from events.forms import AnnouncementForm, EventForm, ZoneForm
from events.models import Announcement, AuditLog, Event, Zone
from events.services import record_audit
from shifts.models import Attendance, Shift, Signup


def build_event_telemetry(event=None):
    """Compute live registered, approved, checked-in, open-seat, and zone occupancy metrics."""
    events_qs = Event.objects.all()
    if event is None:
        event = (
            events_qs.filter(status=Event.Status.LIVE).first()
            or events_qs.filter(status=Event.Status.UPCOMING).first()
            or events_qs.first()
        )

    shifts_qs = Shift.objects.select_related("event", "zone").prefetch_related("signups__attendance")
    if event:
        shifts_qs = shifts_qs.filter(event=event)

    total_capacity = 0
    registered = 0
    approved = 0
    checked_in = 0
    over_capacity_shifts = []

    zone_map = {}
    if event:
        for z in event.zones.select_related("lead").all():
            zone_map[z.id] = {
                "id": z.id,
                "code": z.code,
                "name": z.name,
                "location_hint": z.location_hint,
                "accent_color": z.accent_color,
                "lead_name": z.lead.full_display_name if z.lead else "Unassigned",
                "capacity": 0,
                "registered": 0,
                "approved": 0,
                "checked_in": 0,
                "open_seats": 0,
                "pct": 0,
                "over_capacity": False,
            }

    for shift in shifts_qs:
        active_list = [
            s for s in shift.signups.all()
            if s.status in (Signup.Status.PENDING, Signup.Status.APPROVED)
        ]
        app_list = [s for s in active_list if s.status == Signup.Status.APPROVED]
        chk_count = sum(
            1
            for s in app_list
            if hasattr(s, "attendance")
            and s.attendance.status in (Attendance.Status.CHECKED_IN, Attendance.Status.COMPLETED)
        )
        total_capacity += shift.capacity
        registered += len(active_list)
        approved += len(app_list)
        checked_in += chk_count

        if len(active_list) > shift.capacity:
            over_capacity_shifts.append(shift)

        zm = zone_map.get(shift.zone_id)
        if zm:
            zm["capacity"] += shift.capacity
            zm["registered"] += len(active_list)
            zm["approved"] += len(app_list)
            zm["checked_in"] += chk_count
            if len(active_list) > shift.capacity:
                zm["over_capacity"] = True

    open_seats = max(0, total_capacity - registered)
    for zm in zone_map.values():
        zm["open_seats"] = max(0, zm["capacity"] - zm["registered"])
        zm["pct"] = min(100, int((zm["registered"] / zm["capacity"]) * 100)) if zm["capacity"] else 0

    return {
        "active_event": event,
        "totals": {
            "total_capacity": total_capacity,
            "registered": registered,
            "approved": approved,
            "checked_in": checked_in,
            "open_seats": open_seats,
            "pending": max(0, registered - approved),
            "over_capacity_count": len(over_capacity_shifts),
        },
        "zone_metrics": list(zone_map.values()),
        "over_capacity_shifts": over_capacity_shifts,
    }


@login_required
def dashboard_view(request):
    """Campus Operations Command Center Dashboard."""
    event_id = request.GET.get("event")
    selected_event = None
    if event_id and event_id.isdigit():
        selected_event = Event.objects.filter(pk=int(event_id)).first()

    telemetry = build_event_telemetry(selected_event)
    active_event = telemetry["active_event"]

    all_events = Event.objects.all()
    upcoming_shifts = Shift.objects.select_related("event", "zone").order_by("shift_date", "start_time")
    if active_event:
        upcoming_shifts = upcoming_shifts.filter(event=active_event)

    pending_signups = (
        Signup.objects.select_related("shift", "shift__zone", "volunteer", "volunteer__user")
        .filter(status=Signup.Status.PENDING)
        .order_by("created_at")
    )
    if request.user.role == request.user.Role.ZONE_LEAD:
        pending_signups = pending_signups.filter(shift__zone__lead=request.user)

    my_signups = []
    if hasattr(request.user, "volunteer_profile"):
        my_signups = (
            Signup.objects.select_related("shift", "shift__event", "shift__zone")
            .filter(volunteer=request.user.volunteer_profile)
            .exclude(status=Signup.Status.WITHDRAWN)
            .order_by("shift__shift_date", "shift__start_time")
        )

    announcements = Announcement.objects.select_related("event", "zone", "posted_by")[:5]
    if request.user.is_staff_coordinator:
        recent_audit = AuditLog.objects.all()[:8]
    else:
        recent_audit = AuditLog.objects.filter(actor=request.user)[:8]

    return render(
        request,
        "events/dashboard.html",
        {
            "all_events": all_events,
            "active_event": active_event,
            "totals": telemetry["totals"],
            "zone_metrics": telemetry["zone_metrics"],
            "over_capacity_shifts": telemetry["over_capacity_shifts"],
            "upcoming_shifts": upcoming_shifts[:8],
            "pending_signups": pending_signups[:8],
            "my_signups": my_signups,
            "announcements": announcements,
            "recent_audit": recent_audit,
            "server_now": timezone.localtime(),
        },
    )


@login_required
def event_list_view(request):
    """Manage and inspect college events and work zones."""
    event_form = EventForm()
    zone_form = ZoneForm()

    if request.method == "POST":
        action = request.POST.get("form_action")
        if not request.user.is_organizer_or_above:
            record_audit(
                action="AUTH_DENIED",
                actor=request.user,
                target_type="Event",
                target_id="CREATE",
                result=AuditLog.Result.REJECTED,
                reason="Unauthorized attempt to create event or zone.",
            )
            return HttpResponseForbidden(
                render(
                    request,
                    "403.html",
                    {"reason": "Only Arun (Super Admin) or Event Organizers can create events or zones."},
                )
            )

        if action == "create_event":
            event_form = EventForm(request.POST)
            if event_form.is_valid():
                ev = event_form.save(commit=False)
                ev.code = f"EVT-{timezone.localdate().year}-{uuid.uuid4().hex[:4].upper()}"
                ev.created_by = request.user
                ev.save()
                record_audit(
                    action="EVENT_CREATED",
                    actor=request.user,
                    target_type="Event",
                    target_id=ev.code,
                    new_state={"title": ev.title, "status": ev.status, "date": str(ev.event_date)},
                    result=AuditLog.Result.ACCEPTED,
                    reason="Published college event",
                )
                messages.success(request, f"Created event {ev.code} · {ev.title}.")
                return redirect("events:event_list")
            messages.error(request, "Please fix the event form errors below.")

        elif action == "create_zone":
            zone_form = ZoneForm(request.POST)
            if zone_form.is_valid():
                zn = zone_form.save(commit=False)
                zn.code = f"ZN-{uuid.uuid4().hex[:4].upper()}"
                zn.save()
                record_audit(
                    action="ZONE_CREATED",
                    actor=request.user,
                    target_type="Zone",
                    target_id=zn.code,
                    new_state={"name": zn.name, "event": zn.event.code},
                    result=AuditLog.Result.ACCEPTED,
                    reason="Added operational work zone",
                )
                messages.success(request, f"Added zone {zn.code} · {zn.name}.")
                return redirect("events:event_list")
            messages.error(request, "Could not add zone. Check duplicate zone names.")

    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    category_filter = request.GET.get("category", "").strip()

    events = Event.objects.prefetch_related("zones__lead", "shifts").select_related("created_by")
    if q:
        events = events.filter(Q(code__icontains=q) | Q(title__icontains=q) | Q(venue__icontains=q))
    if status_filter:
        events = events.filter(status=status_filter)
    if category_filter:
        events = events.filter(category=category_filter)

    return render(
        request,
        "events/events.html",
        {
            "events": events,
            "event_form": event_form,
            "zone_form": zone_form,
            "q": q,
            "status_filter": status_filter,
            "category_filter": category_filter,
            "status_choices": Event.Status.choices,
            "category_choices": Event.Category.choices,
        },
    )


@login_required
def announcements_view(request):
    """View and publish live schedule announcements."""
    form = AnnouncementForm()
    if request.method == "POST":
        if not request.user.is_staff_coordinator:
            record_audit(
                action="AUTH_DENIED",
                actor=request.user,
                target_type="Announcement",
                target_id="NEW",
                result=AuditLog.Result.REJECTED,
                reason="Student volunteer attempted to broadcast a coordinator announcement.",
            )
            return HttpResponseForbidden(
                render(
                    request,
                    "403.html",
                    {"reason": "Only coordinators (Admin, Organizer, Zone Lead) can post official announcements."},
                )
            )
        form = AnnouncementForm(request.POST)
        if form.is_valid():
            ann = form.save(commit=False)
            ann.code = f"ANN-{uuid.uuid4().hex[:5].upper()}"
            ann.posted_by = request.user
            ann.save()
            record_audit(
                action="ANNOUNCEMENT_POSTED",
                actor=request.user,
                target_type="Announcement",
                target_id=ann.code,
                new_state={"title": ann.title, "priority": ann.priority},
                result=AuditLog.Result.ACCEPTED,
                reason="Broadcasted schedule notification",
            )
            messages.success(request, f"Broadcasted announcement {ann.code}.")
            return redirect("events:announcements")
        messages.error(request, "Please check the announcement details.")

    priority = request.GET.get("priority", "").strip()
    q = request.GET.get("q", "").strip()

    announcements = Announcement.objects.select_related("event", "zone", "posted_by")
    if priority:
        announcements = announcements.filter(priority=priority)
    if q:
        announcements = announcements.filter(Q(title__icontains=q) | Q(message__icontains=q) | Q(code__icontains=q))

    return render(
        request,
        "events/announcements.html",
        {
            "announcements": announcements,
            "form": form,
            "priority_filter": priority,
            "q": q,
            "priority_choices": Announcement.Priority.choices,
        },
    )


@login_required
def audit_log_view(request):
    """Filterable immutable audit trail (FR-07)."""
    result_filter = request.GET.get("result", "").strip()
    target_filter = request.GET.get("target_type", "").strip()
    q = request.GET.get("q", "").strip()

    logs = AuditLog.objects.all()
    if not request.user.is_staff_coordinator:
        logs = logs.filter(actor=request.user)

    if result_filter:
        logs = logs.filter(result=result_filter)
    if target_filter:
        logs = logs.filter(target_type=target_filter)
    if q:
        logs = logs.filter(
            Q(action__icontains=q)
            | Q(actor_name__icontains=q)
            | Q(target_id__icontains=q)
            | Q(reason__icontains=q)
        )

    return render(
        request,
        "events/audit_log.html",
        {
            "logs": logs[:120],
            "result_filter": result_filter,
            "target_filter": target_filter,
            "q": q,
            "result_choices": AuditLog.Result.choices,
            "target_choices": ["Shift", "Signup", "Attendance", "Event", "Zone", "Announcement", "User"],
        },
    )
