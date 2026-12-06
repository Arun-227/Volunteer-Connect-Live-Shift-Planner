"""Audit logging helper for VolunteerConnect - Live Shift Planner."""

from typing import Any, Optional

from events.models import AuditLog


def record_audit(
    *,
    action: str,
    actor: Any,
    target_type: str,
    target_id: str,
    old_state: Optional[dict] = None,
    new_state: Optional[dict] = None,
    result: str = AuditLog.Result.ACCEPTED,
    reason: str = "",
) -> AuditLog:
    """Persist an immutable AuditLog entry for accepted or rejected actions."""
    is_auth = bool(actor and getattr(actor, "is_authenticated", False))
    actor_obj = actor if is_auth else None
    actor_name = actor.full_display_name if is_auth else "Anonymous"
    actor_role = actor.role if is_auth else "ANONYMOUS"
    return AuditLog.objects.create(
        action=action,
        actor=actor_obj,
        actor_name=actor_name,
        actor_role=actor_role,
        target_type=target_type,
        target_id=str(target_id),
        old_state=old_state or {},
        new_state=new_state or {},
        result=result,
        reason=reason[:255],
    )
