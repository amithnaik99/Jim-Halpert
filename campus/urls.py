from django.urls import path

from . import views

app_name = "campus"

urlpatterns = [
    # Public
    path("location/<int:pk>/", views.location_detail, name="location_detail"),
    path("location/qr/<uuid:token>/", views.location_by_token, name="location_by_token"),
    path("qr/<uuid:token>.png", views.qr_image, name="qr_image"),
    # Administrator
    path("manage/", views.manage, name="manage"),
    path("manage/add/", views.create, name="create"),
    path("manage/<int:pk>/edit/", views.edit, name="edit"),
    path("manage/<int:pk>/delete/", views.delete, name="delete"),
    path("manage/qr-sheet/", views.qr_sheet, name="qr_sheet"),
]
