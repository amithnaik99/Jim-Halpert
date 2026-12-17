from django.urls import path

from . import views

app_name = "fees"

urlpatterns = [
    path("my/", views.my_fees, name="my_fees"),
    path("initiate/", views.initiate, name="initiate"),
    path("mock/<str:order_id>/", views.mock_gateway, name="mock_gateway"),
    path("mock/<str:order_id>/complete/", views.mock_complete, name="mock_complete"),
    path("receipt/<int:pk>/", views.receipt, name="receipt"),
    path("manage/", views.manage, name="manage"),
    path("manage/offline/", views.record_offline, name="record_offline"),
]
