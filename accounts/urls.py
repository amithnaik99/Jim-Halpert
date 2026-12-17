from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("first-login/password/", views.force_password_change, name="force_password_change"),
    path("profile/", views.profile, name="profile"),
    path("password/change/", views.change_password, name="change_password"),
    path("faculty/", views.faculty_list, name="faculty_list"),
    path("faculty/create/", views.faculty_create, name="faculty_create"),
    path("faculty/<int:pk>/edit/", views.faculty_edit, name="faculty_edit"),
]
