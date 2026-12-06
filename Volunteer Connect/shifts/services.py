"""
Concurrency-safe business logic for shift registration, approvals,
withdrawals, attendance check-in, and mid-session capacity adjustments.
"""

import time
import uuid
from dataclasses import dataclass
from typing import Callable, Optional

from django.db import IntegrityError, OperationalError, connection, transaction
from django.db.models import F
from django.utils import timezone

from accounts.models import User, Volunteer
from events.models import Announcement, AuditLog, Event
from events.services import record_audit
from shifts.models import Attendance, IdempotencyRecord, Shift, Signup


@dataclass
class ServiceResult:
    ok: bool
    status_code: int
    code: str
    message: str
    data: dict


class BusinessRuleError(Exception):
    """Raised inside atomic blocks for expected rule/concurrency rejections."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        audit_action: str,
        target_type: str,
        target_id: str,
        old_state: Optional[dict] = None,
        new_state: Optional[dict] = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.audit_action = audit_action
        self.target_type = target_type
        self.target_id = target_id
        self.old_state = old_state or {}
        self.new_state = new_state or {}


def can_manage_zone(user: User, zone) -> bool:
    """Admins and Organizers manage all zones; Zone Leads manage only their assigned zone."""
    if not user or not user.is_authenticated:
        return False
    if user.is_organizer_or_above:
        return True
    if user.role == User.Role.ZONE_LEAD and zone and zone.lead_id == user.id:
        return True
    return False


def _retry_on_sqlite_lock(fn: Callable[[], ServiceResult], max_retries: int = 12) -> ServiceResult:
    """Retry any transient SQLite table/database lock across the whole operation."""
    last_exc = None
    for attempt in range(max_retries):
        try:
            if connection.vendor == "sqlite":
                with connection.cursor() as cursor:
                    cursor.execute("PRAGMA busy_timeout = 5000;")
            return fn()
        except OperationalError as exc:
            last_exc = exc
            if "locked" in str(exc).lower() and attempt < max_retries - 1:
                time.sleep(0.03 * (attempt + 1))
                continue
            raise
    raise last_exc


def _run_serialized_tx(fn: Callable[[], ServiceResult], max_retries: int = 12) -> ServiceResult:
    """Execute fn inside transaction.atomic() with SQLite lock retry."""
    def _atomic_call():
        with transaction.atomic():
            return fn()
    return _retry_on_sqlite_lock(_atomic_call, max_retries=max_retries)


def _check_idempotency(actor: User, endpoint: str, key: Optional[str]) -> Optional[ServiceResult]:
    if not key:
        return None
    existing = IdempotencyRecord.objects.filter(key=key, actor=actor, endpoint=endpoint).first()
    if existing:
        payload = existing.response_payload or {}
        return ServiceResult(
            ok=200 <= existing.response_status < 300,
            status_code=existing.response_status,
            code=payload.get("code", "IDEMPOTENT_REPLAY"),
            message=payload.get("message", "Duplicate request replayed safely."),
            data={**payload.get("data", {}), "idempotent_replay": True},
        )
    return None


def _save_idempotency(actor: User, endpoint: str, key: Optional[str], result: ServiceResult) -> None:
    if not key:
        return
    IdempotencyRecord.objects.get_or_create(
        key=key,
        defaults={
            "actor": actor,
            "endpoint": endpoint,
            "response_status": result.status_code,
            "response_payload": {
                "code": result.code,
                "message": result.message,
                "data": result.data,
            },
        },
    )


def register_volunteer_for_shift(
    *,
    actor: User,
    shift_id: int,
    volunteer_id: Optional[int] = None,
    role_note: str = "",
    auto_approve: bool = False,
    idempotency_key: Optional[str] = None,
) -> ServiceResult:
    """
    Atomically register or assign a volunteer to a shift.
    Enforces authorization, duplicate check, time-overlap check, and seat capacity.
    """
    endpoint = "shift_signup"
    replay = _check_idempotency(actor, endpoint, idempotency_key)
    if replay:
        return replay

    def _run_full() -> ServiceResult:
        try:
            shift_preview = Shift.objects.select_related("zone", "event").get(pk=shift_id)
        except Shift.DoesNotExist:
            return ServiceResult(False, 404, "SHIFT_NOT_FOUND", "Requested shift does not exist.", {})

        # Authorization gate
        if volunteer_id is not None:
            try:
                target_volunteer = Volunteer.objects.select_related("user").get(pk=volunteer_id)
            except Volunteer.DoesNotExist:
                return ServiceResult(False, 404, "VOLUNTEER_NOT_FOUND", "Student volunteer not found.", {})

            is_self = hasattr(actor, "volunteer_profile") and actor.volunteer_profile.id == target_volunteer.id
            if not is_self and not can_manage_zone(actor, shift_preview.zone):
                record_audit(
                    action="AUTH_DENIED",
                    actor=actor,
                    target_type="Shift",
                    target_id=shift_preview.code,
                    new_state={"requested_volunteer": target_volunteer.volunteer_code},
                    result=AuditLog.Result.REJECTED,
                    reason="Unauthorized attempt to assign another volunteer.",
                )
                return ServiceResult(
                    False,
                    403,
                    "PERMISSION_DENIED",
                    "Permission denied: you cannot assign other volunteers outside your authority.",
                    {},
                )
        else:
            if not hasattr(actor, "volunteer_profile"):
                record_audit(
                    action="AUTH_DENIED",
                    actor=actor,
                    target_type="Shift",
                    target_id=shift_preview.code,
                    result=AuditLog.Result.REJECTED,
                    reason="Coordinator account has no volunteer profile; select a student volunteer.",
                )
                return ServiceResult(
                    False,
                    400,
                    "VOLUNTEER_REQUIRED",
                    "Select a student volunteer to assign to this shift.",
                    {},
                )
            target_volunteer = actor.volunteer_profile

        if auto_approve and not can_manage_zone(actor, shift_preview.zone):
            record_audit(
                action="AUTH_DENIED",
                actor=actor,
                target_type="Shift",
                target_id=shift_preview.code,
                result=AuditLog.Result.REJECTED,
                reason="Volunteer cannot self-approve a shift assignment.",
            )
            return ServiceResult(
                False,
                403,
                "PERMISSION_DENIED",
                "Permission denied: only organizers or the assigned zone lead can approve assignments.",
                {},
            )

        def _op() -> ServiceResult:
            # Acquire immediate row write lock on Shift to serialize concurrent last-seat signups
            Shift.objects.filter(pk=shift_id).update(version=F("version") + 1)
            shift = Shift.objects.select_related("event", "zone").get(pk=shift_id)

            if shift.status == Shift.Status.CLOSED or shift.event.status == Event.Status.COMPLETED:
                raise BusinessRuleError(
                    status_code=409,
                    code="SHIFT_CLOSED",
                    message=f"{shift.code} ({shift.title}) is closed for registrations.",
                    audit_action="SIGNUP_REJECTED",
                    target_type="Shift",
                    target_id=shift.code,
                    new_state={"volunteer": target_volunteer.volunteer_code, "shift_status": shift.status},
                )

            # 1. Duplicate active signup check
            existing_active = Signup.objects.filter(
                shift=shift,
                volunteer=target_volunteer,
                status__in=[Signup.Status.PENDING, Signup.Status.APPROVED],
            ).first()
            if existing_active:
                raise BusinessRuleError(
                    status_code=409,
                    code="DUPLICATE_SIGNUP",
                    message=(
                        f"{target_volunteer.user.full_display_name} is already registered for "
                        f"{shift.code} ({existing_active.get_status_display()})."
                    ),
                    audit_action="SIGNUP_REJECTED",
                    target_type="Shift",
                    target_id=shift.code,
                    new_state={
                        "volunteer": target_volunteer.volunteer_code,
                        "existing_signup": existing_active.code,
                    },
                )

            # 2. Overlapping shift check across all PENDING/APPROVED signups for this volunteer
            active_other_signups = (
                Signup.objects.select_related("shift", "shift__zone")
                .filter(
                    volunteer=target_volunteer,
                    status__in=[Signup.Status.PENDING, Signup.Status.APPROVED],
                    shift__shift_date=shift.shift_date,
                    shift__start_time__lt=shift.end_time,
                    shift__end_time__gt=shift.start_time,
                )
                .exclude(shift=shift)
            )
            clashing = active_other_signups.first()
            if clashing:
                raise BusinessRuleError(
                    status_code=409,
                    code="SHIFT_OVERLAP",
                    message=(
                        f"Schedule conflict: {target_volunteer.user.full_display_name} already has "
                        f"{clashing.shift.code} ({clashing.shift.title}, "
                        f"{clashing.shift.start_time:%H:%M}-{clashing.shift.end_time:%H:%M})."
                    ),
                    audit_action="OVERLAP_BLOCKED",
                    target_type="Shift",
                    target_id=shift.code,
                    new_state={
                        "volunteer": target_volunteer.volunteer_code,
                        "clashing_shift": clashing.shift.code,
                    },
                )

            # 3. Capacity check (counts PENDING + APPROVED so last-seat race never oversubscribes)
            active_count = shift.signups.filter(
                status__in=[Signup.Status.PENDING, Signup.Status.APPROVED]
            ).count()
            if active_count >= shift.capacity:
                raise BusinessRuleError(
                    status_code=409,
                    code="SHIFT_FULL",
                    message=(
                        f"Shift {shift.code} ({shift.title}) has reached capacity "
                        f"({active_count}/{shift.capacity}). No open seats remain."
                    ),
                    audit_action="SIGNUP_REJECTED",
                    target_type="Shift",
                    target_id=shift.code,
                    old_state={"active_count": active_count, "capacity": shift.capacity},
                    new_state={"volunteer": target_volunteer.volunteer_code, "rejected_reason": "FULL"},
                )

            signup_status = Signup.Status.APPROVED if auto_approve else Signup.Status.PENDING
            signup_code = f"SGN-{shift.id:02d}{target_volunteer.id:02d}-{uuid.uuid4().hex[:4].upper()}"
            signup = Signup.objects.create(
                code=signup_code,
                shift=shift,
                volunteer=target_volunteer,
                status=signup_status,
                role_note=role_note.strip()[:80],
                reviewed_by=actor if auto_approve else None,
                reviewed_at=timezone.now() if auto_approve else None,
            )
            if auto_approve:
                Attendance.objects.get_or_create(signup=signup)

            old_shift_status = shift.status
            new_shift_status = shift.refresh_operational_status(save=True)

            record_audit(
                action="VOLUNTEER_ASSIGNED" if auto_approve else "SIGNUP_CREATED",
                actor=actor,
                target_type="Signup",
                target_id=signup.code,
                old_state={"shift_status": old_shift_status, "active_count": active_count},
                new_state={
                    "shift": shift.code,
                    "volunteer": target_volunteer.volunteer_code,
                    "signup_status": signup.status,
                    "active_count": active_count + 1,
                    "shift_status": new_shift_status,
                },
                result=AuditLog.Result.ACCEPTED,
                reason=f"{'Direct assignment' if auto_approve else 'Student registration'} for {shift.title}",
            )

            res = ServiceResult(
                True,
                201,
                "SIGNUP_CREATED",
                (
                    f"{target_volunteer.user.full_display_name} assigned & approved for {shift.code}."
                    if auto_approve
                    else f"Registered {target_volunteer.user.full_display_name} for {shift.code} (Pending approval)."
                ),
                {
                    "signup_id": signup.id,
                    "signup_code": signup.code,
                    "signup_status": signup.status,
                    "shift_code": shift.code,
                    "open_seats": shift.open_seats,
                },
            )
            _save_idempotency(actor, endpoint, idempotency_key, res)
            return res

        try:
            with transaction.atomic():
                return _op()
        except BusinessRuleError as bre:
            record_audit(
                action=bre.audit_action,
                actor=actor,
                target_type=bre.target_type,
                target_id=bre.target_id,
                old_state=bre.old_state,
                new_state=bre.new_state,
                result=AuditLog.Result.REJECTED,
                reason=bre.message,
            )
            res = ServiceResult(False, bre.status_code, bre.code, bre.message, {})
            _save_idempotency(actor, endpoint, idempotency_key, res)
            return res
        except IntegrityError as exc:
            msg = f"Concurrent duplicate signup blocked by database constraint on {shift_preview.code}."
            record_audit(
                action="SIGNUP_REJECTED",
                actor=actor,
                target_type="Shift",
                target_id=shift_preview.code,
                result=AuditLog.Result.REJECTED,
                reason=str(exc)[:200],
            )
            return ServiceResult(False, 409, "CONFLICT_CONSTRAINT", msg, {})

    return _retry_on_sqlite_lock(_run_full, max_retries=16)


def review_signup(
    *,
    actor: User,
    signup_id: int,
    decision: str,
    reason: str = "",
    idempotency_key: Optional[str] = None,
) -> ServiceResult:
    """Approve or reject a volunteer signup (Organizer, Admin, or assigned Zone Lead only)."""
    endpoint = f"signup_review_{decision.lower()}"
    replay = _check_idempotency(actor, endpoint, idempotency_key)
    if replay:
        return replay

    try:
        signup_preview = Signup.objects.select_related("shift__zone", "volunteer__user").get(pk=signup_id)
    except Signup.DoesNotExist:
        return ServiceResult(False, 404, "SIGNUP_NOT_FOUND", "Signup record not found.", {})

    if not can_manage_zone(actor, signup_preview.shift.zone):
        record_audit(
            action="AUTH_DENIED",
            actor=actor,
            target_type="Signup",
            target_id=signup_preview.code,
            new_state={"attempted_decision": decision},
            result=AuditLog.Result.REJECTED,
            reason="Unauthorized user attempted to approve/reject a volunteer signup.",
        )
        return ServiceResult(
            False,
            403,
            "PERMISSION_DENIED",
            "Permission denied: only Admin, Event Organizer, or the Zone Lead can review signups.",
            {},
        )

    decision_upper = decision.upper()
    if decision_upper not in ("APPROVE", "REJECT"):
        return ServiceResult(False, 400, "INVALID_DECISION", "Decision must be APPROVE or REJECT.", {})

    def _op() -> ServiceResult:
        Shift.objects.filter(pk=signup_preview.shift_id).update(version=F("version") + 1)
        signup = Signup.objects.select_related("shift", "shift__zone", "volunteer__user").get(pk=signup_id)
        shift = signup.shift
        old_status = signup.status

        if decision_upper == "APPROVE":
            if signup.status == Signup.Status.APPROVED:
                return ServiceResult(True, 200, "ALREADY_APPROVED", f"{signup.code} is already approved.", {})
            if signup.status in (Signup.Status.WITHDRAWN, Signup.Status.REJECTED):
                # Re-approving a rejected/withdrawn signup must obey capacity & overlap rules
                active_count = shift.signups.filter(
                    status__in=[Signup.Status.PENDING, Signup.Status.APPROVED]
                ).count()
                if active_count >= shift.capacity:
                    raise BusinessRuleError(
                        status_code=409,
                        code="SHIFT_FULL",
                        message=f"Cannot re-approve {signup.code}: {shift.code} is at capacity.",
                        audit_action="SIGNUP_REJECTED",
                        target_type="Signup",
                        target_id=signup.code,
                    )

            clashing = (
                Signup.objects.select_related("shift")
                .filter(
                    volunteer=signup.volunteer,
                    status=Signup.Status.APPROVED,
                    shift__shift_date=shift.shift_date,
                    shift__start_time__lt=shift.end_time,
                    shift__end_time__gt=shift.start_time,
                )
                .exclude(pk=signup.pk)
                .first()
            )
            if clashing:
                raise BusinessRuleError(
                    status_code=409,
                    code="SHIFT_OVERLAP",
                    message=(
                        f"Cannot approve: {signup.volunteer.user.full_display_name} already approved for "
                        f"overlapping shift {clashing.shift.code}."
                    ),
                    audit_action="OVERLAP_BLOCKED",
                    target_type="Signup",
                    target_id=signup.code,
                    new_state={"clashing_shift": clashing.shift.code},
                )

            signup.status = Signup.Status.APPROVED
            signup.reviewed_by = actor
            signup.reviewed_at = timezone.now()
            signup.rejection_reason = ""
            signup.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"])
            Attendance.objects.get_or_create(signup=signup)
            shift.refresh_operational_status(save=True)

            record_audit(
                action="SIGNUP_APPROVED",
                actor=actor,
                target_type="Signup",
                target_id=signup.code,
                old_state={"status": old_status},
                new_state={"status": signup.status, "shift": shift.code, "volunteer": signup.volunteer.volunteer_code},
                result=AuditLog.Result.ACCEPTED,
                reason=reason or "Volunteer approved for shift duty",
            )
            res = ServiceResult(
                True,
                200,
                "SIGNUP_APPROVED",
                f"Approved {signup.volunteer.user.full_display_name} for {shift.code}.",
                {"signup_code": signup.code, "status": signup.status},
            )
            _save_idempotency(actor, endpoint, idempotency_key, res)
            return res

        # REJECT
        signup.status = Signup.Status.REJECTED
        signup.reviewed_by = actor
        signup.reviewed_at = timezone.now()
        signup.rejection_reason = reason.strip()[:200] or "Declined by coordinator"
        signup.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"])
        shift.refresh_operational_status(save=True)

        record_audit(
            action="SIGNUP_REJECTED",
            actor=actor,
            target_type="Signup",
            target_id=signup.code,
            old_state={"status": old_status},
            new_state={"status": signup.status, "open_seats": shift.open_seats},
            result=AuditLog.Result.ACCEPTED,
            reason=signup.rejection_reason,
        )
        res = ServiceResult(
            True,
            200,
            "SIGNUP_REJECTED",
            f"Declined {signup.volunteer.user.full_display_name} for {shift.code}; seat released.",
            {"signup_code": signup.code, "status": signup.status, "open_seats": shift.open_seats},
        )
        _save_idempotency(actor, endpoint, idempotency_key, res)
        return res

    try:
        return _run_serialized_tx(_op)
    except BusinessRuleError as bre:
        record_audit(
            action=bre.audit_action,
            actor=actor,
            target_type=bre.target_type,
            target_id=bre.target_id,
            old_state=bre.old_state,
            new_state=bre.new_state,
            result=AuditLog.Result.REJECTED,
            reason=bre.message,
        )
        return ServiceResult(False, bre.status_code, bre.code, bre.message, {})


def withdraw_signup(
    *,
    actor: User,
    signup_id: int,
    idempotency_key: Optional[str] = None,
) -> ServiceResult:
    """Withdraw an active signup and automatically reopen the vacated seat."""
    endpoint = "signup_withdraw"
    replay = _check_idempotency(actor, endpoint, idempotency_key)
    if replay:
        return replay

    try:
        signup_preview = Signup.objects.select_related("shift__zone", "volunteer__user").get(pk=signup_id)
    except Signup.DoesNotExist:
        return ServiceResult(False, 404, "SIGNUP_NOT_FOUND", "Signup record not found.", {})

    is_owner = hasattr(actor, "volunteer_profile") and actor.volunteer_profile.id == signup_preview.volunteer_id
    if not is_owner and not can_manage_zone(actor, signup_preview.shift.zone):
        record_audit(
            action="AUTH_DENIED",
            actor=actor,
            target_type="Signup",
            target_id=signup_preview.code,
            result=AuditLog.Result.REJECTED,
            reason="Unauthorized attempt to withdraw another volunteer's shift signup.",
        )
        return ServiceResult(
            False,
            403,
            "PERMISSION_DENIED",
            "Permission denied: you cannot withdraw another volunteer's signup.",
            {},
        )

    def _op() -> ServiceResult:
        Shift.objects.filter(pk=signup_preview.shift_id).update(version=F("version") + 1)
        signup = Signup.objects.select_related("shift", "volunteer__user").get(pk=signup_id)
        shift = signup.shift
        old_status = signup.status

        if old_status == Signup.Status.WITHDRAWN:
            return ServiceResult(True, 200, "ALREADY_WITHDRAWN", f"{signup.code} is already withdrawn.", {})
        if old_status == Signup.Status.REJECTED:
            return ServiceResult(False, 409, "CANNOT_WITHDRAW_REJECTED", "Rejected signups cannot be withdrawn.", {})

        signup.status = Signup.Status.WITHDRAWN
        signup.save(update_fields=["status", "updated_at"])
        old_shift_status = shift.status
        new_shift_status = shift.refresh_operational_status(save=True)

        record_audit(
            action="SIGNUP_WITHDRAWN",
            actor=actor,
            target_type="Signup",
            target_id=signup.code,
            old_state={"status": old_status, "shift_status": old_shift_status},
            new_state={
                "status": signup.status,
                "shift_status": new_shift_status,
                "open_seats": shift.open_seats,
            },
            result=AuditLog.Result.ACCEPTED,
            reason="Volunteer withdrew; shift vacancy updated",
        )
        res = ServiceResult(
            True,
            200,
            "SIGNUP_WITHDRAWN",
            f"Withdrew from {shift.code}. Open seats now: {shift.open_seats}/{shift.capacity}.",
            {"signup_code": signup.code, "open_seats": shift.open_seats, "shift_status": new_shift_status},
        )
        _save_idempotency(actor, endpoint, idempotency_key, res)
        return res

    return _run_serialized_tx(_op)


def update_shift_capacity(
    *,
    actor: User,
    shift_id: int,
    new_capacity: int,
    reason: str = "",
    idempotency_key: Optional[str] = None,
) -> ServiceResult:
    """
    Adjust shift capacity mid-session while preserving all existing signups and AuditLog history.
    If active signups exceed new_capacity, transition shift to OVER_CAPACITY and emit an alert.
    """
    endpoint = "shift_capacity_update"
    replay = _check_idempotency(actor, endpoint, idempotency_key)
    if replay:
        return replay

    try:
        shift_preview = Shift.objects.select_related("zone", "event").get(pk=shift_id)
    except Shift.DoesNotExist:
        return ServiceResult(False, 404, "SHIFT_NOT_FOUND", "Shift not found.", {})

    if not can_manage_zone(actor, shift_preview.zone):
        record_audit(
            action="AUTH_DENIED",
            actor=actor,
            target_type="Shift",
            target_id=shift_preview.code,
            new_state={"attempted_capacity": new_capacity},
            result=AuditLog.Result.REJECTED,
            reason="Unauthorized attempt to modify shift capacity.",
        )
        return ServiceResult(
            False,
            403,
            "PERMISSION_DENIED",
            "Permission denied: only Admin, Organizer, or assigned Zone Lead can change shift capacity.",
            {},
        )

    if new_capacity < 1:
        return ServiceResult(False, 400, "INVALID_CAPACITY", "Shift capacity must be at least 1.", {})

    def _op() -> ServiceResult:
        Shift.objects.filter(pk=shift_id).update(version=F("version") + 1)
        shift = Shift.objects.select_related("event", "zone").get(pk=shift_id)
        old_capacity = shift.capacity
        old_status = shift.status
        active_count = shift.active_count

        shift.capacity = new_capacity
        shift.save(update_fields=["capacity", "updated_at"])
        new_status = shift.refresh_operational_status(save=True)

        over_by = max(0, active_count - new_capacity)
        record_audit(
            action="CAPACITY_UPDATED",
            actor=actor,
            target_type="Shift",
            target_id=shift.code,
            old_state={"capacity": old_capacity, "status": old_status, "active_count": active_count},
            new_state={
                "capacity": new_capacity,
                "status": new_status,
                "active_count": active_count,
                "over_by": over_by,
            },
            result=AuditLog.Result.ACCEPTED,
            reason=reason.strip() or f"Mid-session capacity adjusted from {old_capacity} to {new_capacity}",
        )

        if over_by > 0:
            Announcement.objects.create(
                code=f"ANN-{uuid.uuid4().hex[:6].upper()}",
                event=shift.event,
                zone=shift.zone,
                title=f"Capacity Alert: {shift.code} ({shift.title})",
                message=(
                    f"Shift capacity reduced to {new_capacity} while {active_count} volunteers are active "
                    f"(over by {over_by}). New signups are paused; existing logs & assignments remain intact "
                    f"for safe coordinator reassignment."
                ),
                priority=Announcement.Priority.URGENT,
                posted_by=actor,
            )

        msg = (
            f"{shift.code} capacity updated to {new_capacity}. OVER CAPACITY by {over_by} — new signups blocked; audit history preserved."
            if over_by > 0
            else f"{shift.code} capacity updated from {old_capacity} to {new_capacity} ({shift.open_seats} open seats)."
        )
        res = ServiceResult(
            True,
            200,
            "CAPACITY_UPDATED",
            msg,
            {
                "shift_code": shift.code,
                "capacity": new_capacity,
                "active_count": active_count,
                "open_seats": shift.open_seats,
                "over_by": over_by,
                "status": new_status,
            },
        )
        _save_idempotency(actor, endpoint, idempotency_key, res)
        return res

    return _run_serialized_tx(_op)


def mark_attendance(
    *,
    actor: User,
    signup_id: int,
    new_status: str,
    notes: str = "",
) -> ServiceResult:
    """Update volunteer check-in / shift completion status for an approved signup."""
    try:
        signup = Signup.objects.select_related("shift__zone", "volunteer__user").get(pk=signup_id)
    except Signup.DoesNotExist:
        return ServiceResult(False, 404, "SIGNUP_NOT_FOUND", "Signup record not found.", {})

    if not can_manage_zone(actor, signup.shift.zone):
        record_audit(
            action="AUTH_DENIED",
            actor=actor,
            target_type="Attendance",
            target_id=signup.code,
            result=AuditLog.Result.REJECTED,
            reason="Unauthorized attendance update attempt.",
        )
        return ServiceResult(
            False,
            403,
            "PERMISSION_DENIED",
            "Permission denied: only coordinators or the zone lead can mark attendance.",
            {},
        )

    if signup.status != Signup.Status.APPROVED:
        return ServiceResult(
            False,
            409,
            "SIGNUP_NOT_APPROVED",
            "Only APPROVED volunteers can be checked in for a shift.",
            {},
        )

    valid_statuses = {choice[0] for choice in Attendance.Status.choices}
    if new_status not in valid_statuses:
        return ServiceResult(False, 400, "INVALID_ATTENDANCE_STATUS", "Invalid attendance status.", {})

    with transaction.atomic():
        att, _ = Attendance.objects.get_or_create(signup=signup)
        old_status = att.status
        att.status = new_status
        att.marked_by = actor
        if notes:
            att.notes = notes.strip()[:160]
        now = timezone.now()
        if new_status == Attendance.Status.CHECKED_IN and not att.checked_in_at:
            att.checked_in_at = now
        elif new_status == Attendance.Status.COMPLETED:
            if not att.checked_in_at:
                att.checked_in_at = now
            att.checked_out_at = now
        att.save()

        record_audit(
            action="ATTENDANCE_UPDATED",
            actor=actor,
            target_type="Attendance",
            target_id=signup.code,
            old_state={"status": old_status},
            new_state={"status": att.status, "volunteer": signup.volunteer.volunteer_code, "shift": signup.shift.code},
            result=AuditLog.Result.ACCEPTED,
            reason=f"Marked {att.get_status_display()}",
        )

    return ServiceResult(
        True,
        200,
        "ATTENDANCE_UPDATED",
        f"{signup.volunteer.user.full_display_name} marked {att.get_status_display()} for {signup.shift.code}.",
        {"signup_code": signup.code, "attendance_status": att.status},
    )
