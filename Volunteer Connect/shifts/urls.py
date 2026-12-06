from django.urls import path

from shifts import views

app_name = "shifts"

urlpatterns = [
    path("planner/", views.planner_view, name="planner"),
    path("counter/", views.live_counter_view, name="counter"),
    path("approvals/", views.approvals_view, name="approvals"),
    path("shifts/create/", views.create_shift_view, name="create_shift"),
    path("shifts/<int:shift_id>/signup/", views.signup_action_view, name="signup"),
    path("shifts/<int:shift_id>/capacity/", views.update_capacity_action_view, name="update_capacity"),
    path("signups/<int:signup_id>/review/", views.review_signup_action_view, name="review_signup"),
    path("signups/<int:signup_id>/withdraw/", views.withdraw_signup_action_view, name="withdraw_signup"),
    path("signups/<int:signup_id>/attendance/", views.mark_attendance_action_view, name="mark_attendance"),
    path("api/live-snapshot/", views.api_live_snapshot_view, name="api_live_snapshot"),
    path("api/health/", views.api_health_view, name="api_health"),
]
