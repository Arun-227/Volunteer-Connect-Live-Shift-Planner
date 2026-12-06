"""App configuration and automatic shift status/attendance sync signals."""

from django.apps import AppConfig


def _sync_shift_on_signup_change(sender, instance, **kwargs):
    """Ensure Shift status & Attendance stay synchronized even on Django Admin edits."""
    from shifts.models import Attendance, Signup

    if instance.status == Signup.Status.APPROVED:
        Attendance.objects.get_or_create(signup=instance)
    if instance.shift_id:
        instance.shift.refresh_operational_status(save=True)


def _sync_shift_on_signup_delete(sender, instance, **kwargs):
    """Recompute shift vacancy status when a signup is removed via Django Admin."""
    from shifts.models import Shift

    shift = Shift.objects.filter(pk=instance.shift_id).first()
    if shift is not None:
        shift.refresh_operational_status(save=True)


class ShiftsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "shifts"
    verbose_name = "Shift Planner, Signups & Attendance"

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from shifts.models import Signup

        post_save.connect(
            _sync_shift_on_signup_change,
            sender=Signup,
            dispatch_uid="volunteerconnect_signup_post_save",
        )
        post_delete.connect(
            _sync_shift_on_signup_delete,
            sender=Signup,
            dispatch_uid="volunteerconnect_signup_post_delete",
        )
