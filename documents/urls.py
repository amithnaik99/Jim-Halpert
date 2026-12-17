from django.urls import path

from . import views

app_name = "documents"

urlpatterns = [
    path("my/", views.my_documents, name="my_documents"),
    path("upload/", views.upload, name="upload"),
    path("review/", views.review_queue, name="review_queue"),
    path("review/<int:pk>/", views.review, name="review"),
]
