"""Global template context for VolunteerConnect - Live Shift Planner."""

from django.conf import settings


def portal_context(request):
    """Expose project title, live polling timings, and role flags to all templates."""
    user = getattr(request, "user", None)
    return {
        "PROJECT_TITLE": "VolunteerConnect - Live Shift Planner",
        "LIVE_POLL_INTERVAL_MS": settings.LIVE_POLL_INTERVAL_MS,
        "STALE_THRESHOLD_MS": settings.STALE_THRESHOLD_MS,
        "is_coordinator": bool(user and user.is_authenticated and user.is_staff_coordinator),
        "is_organizer": bool(user and user.is_authenticated and user.is_organizer_or_above),
        "is_admin": bool(user and user.is_authenticated and user.is_admin_role),
    }
