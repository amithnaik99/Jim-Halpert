from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("", views.notification_list, name="list"),
    path("create/", views.create, name="create"),
    path("manage/", views.manage, name="manage"),
    path("<int:pk>/read/", views.mark_read, name="mark_read"),
    path("<int:pk>/delete/", views.delete, name="delete"),
]
