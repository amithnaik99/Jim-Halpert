from django.urls import path

from . import views

app_name = "students"

urlpatterns = [
    path("import/", views.import_students, name="import"),
    path("import/template/", views.sample_template, name="sample_template"),
    path("add/", views.add_student, name="add"),
    path("manage/", views.manage, name="manage"),
    path("manage/<int:pk>/", views.detail, name="detail"),
    path("my/subjects/", views.my_subjects, name="my_subjects"),
    path("my/digital-id/", views.digital_id, name="digital_id"),
    path("my/digital-id/qr.png", views.digital_id_qr, name="digital_id_qr"),
]
