"""Root URL configuration for NHCE Digital Campus."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("core.urls")),
    path("accounts/", include("accounts.urls")),
    path("dashboard/", include("dashboard.urls")),
    path("students/", include("students.urls")),
    path("academics/", include("academics.urls")),
    path("attendance/", include("attendance.urls")),
    path("courses/", include("courses.urls")),
    path("materials/", include("materials.urls")),
    path("assessments/", include("assessments.urls")),
    path("documents/", include("documents.urls")),
    path("fees/", include("fees.urls")),
    path("hostel/", include("hostel.urls")),
    path("campus/", include("campus.urls")),
    path("notifications/", include("notifications.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
