"""Root URL routing and safe custom error handlers for VolunteerConnect - Live Shift Planner."""

from django.contrib import admin
from django.shortcuts import render
from django.urls import include, path


def custom_403(request, exception=None):
    return render(
        request,
        "403.html",
        {"reason": "You do not have permission to perform this action or view this page."},
        status=403,
    )


def custom_404(request, exception=None):
    return render(request, "404.html", status=404)


def custom_500(request):
    return render(request, "500.html", status=500)


urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("events.urls")),
    path("", include("shifts.urls")),
]

handler403 = "volunteerconnect.urls.custom_403"
handler404 = "volunteerconnect.urls.custom_404"
handler500 = "volunteerconnect.urls.custom_500"
