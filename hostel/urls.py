from django.urls import path

from . import views

app_name = "hostel"

urlpatterns = [
    # Student
    path("", views.browse, name="browse"),
    path("apply/<int:room_pk>/", views.apply, name="apply"),
    path("my-applications/", views.my_applications, name="my_applications"),
    path("complain/", views.complain, name="complain"),
    # Administrator
    path("manage/", views.manage, name="manage"),
    path("manage/decide/<int:pk>/", views.decide, name="decide"),
    path("manage/buildings/add/", views.building_create, name="building_create"),
    path("manage/rooms/add/", views.room_create, name="room_create"),
    path("manage/rooms/<int:pk>/toggle/", views.room_toggle, name="room_toggle"),
    path("manage/complaints/<int:pk>/resolve/", views.resolve_complaint, name="resolve_complaint"),
]
