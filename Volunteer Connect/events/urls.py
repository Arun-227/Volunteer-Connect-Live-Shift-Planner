from django.urls import path

from events import views

app_name = "events"

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),
    path("events/", views.event_list_view, name="event_list"),
    path("announcements/", views.announcements_view, name="announcements"),
    path("audit-log/", views.audit_log_view, name="audit_log"),
]
