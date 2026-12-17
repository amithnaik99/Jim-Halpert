from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("campus/", views.explore_campus, name="explore_campus"),
    path("campus/scan/", views.scan_qr, name="scan_qr"),
    path("help/", views.get_help, name="get_help"),
    path("manage/help/", views.get_help_manage, name="get_help_manage"),
    path("manage/branding/", views.institution_settings, name="institution_settings"),
]
