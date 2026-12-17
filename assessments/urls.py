from django.urls import path

from . import views

app_name = "assessments"

urlpatterns = [
    path("subject/<int:pk>/", views.subject, name="subject"),
    path("subject/<int:subject_pk>/create/", views.create, name="create"),
    path("test/<int:pk>/", views.test_detail, name="test_detail"),
    path("test/<int:pk>/submit/", views.submit, name="submit"),
    path("submission/<int:pk>/review/", views.review, name="review"),
]
