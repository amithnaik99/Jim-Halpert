from django.urls import path

from . import views

app_name = "materials"

urlpatterns = [
    path("subject/<int:pk>/", views.subject, name="subject"),
    path("upload/", views.upload, name="upload"),
    path("upload/recorded/", views.upload_recorded, name="upload_recorded"),
    path("material/<int:pk>/save/", views.save_material, name="save_material"),
    path("my/saved/", views.my_saved, name="my_saved"),
]
