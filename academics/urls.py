from django.urls import path

from . import views

app_name = "academics"

urlpatterns = [
    path("", views.manage, name="manage"),

    # Departments
    path("departments/", views.department_list, name="department_list"),
    path("departments/create/", views.department_create, name="department_create"),
    path("departments/<int:pk>/edit/", views.department_edit, name="department_edit"),
    path("departments/<int:pk>/delete/", views.department_delete, name="department_delete"),

    # Programmes
    path("programmes/", views.programme_list, name="programme_list"),
    path("programmes/create/", views.programme_create, name="programme_create"),
    path("programmes/<int:pk>/edit/", views.programme_edit, name="programme_edit"),
    path("programmes/<int:pk>/delete/", views.programme_delete, name="programme_delete"),

    # Academic schemes
    path("schemes/", views.scheme_list, name="scheme_list"),
    path("schemes/create/", views.scheme_create, name="scheme_create"),
    path("schemes/<int:pk>/edit/", views.scheme_edit, name="scheme_edit"),
    path("schemes/<int:pk>/delete/", views.scheme_delete, name="scheme_delete"),

    # Admission batches
    path("batches/", views.batch_list, name="batch_list"),
    path("batches/create/", views.batch_create, name="batch_create"),
    path("batches/<int:pk>/edit/", views.batch_edit, name="batch_edit"),
    path("batches/<int:pk>/delete/", views.batch_delete, name="batch_delete"),

    # Semesters
    path("semesters/", views.semester_list, name="semester_list"),
    path("semesters/create/", views.semester_create, name="semester_create"),
    path("semesters/<int:pk>/edit/", views.semester_edit, name="semester_edit"),
    path("semesters/<int:pk>/delete/", views.semester_delete, name="semester_delete"),

    # Sections
    path("sections/", views.section_list, name="section_list"),
    path("sections/create/", views.section_create, name="section_create"),
    path("sections/<int:pk>/edit/", views.section_edit, name="section_edit"),
    path("sections/<int:pk>/delete/", views.section_delete, name="section_delete"),

    # Subjects
    path("subjects/", views.subject_list, name="subject_list"),
    path("subjects/create/", views.subject_create, name="subject_create"),
    path("subjects/<int:pk>/edit/", views.subject_edit, name="subject_edit"),
    path("subjects/<int:pk>/delete/", views.subject_delete, name="subject_delete"),

    # Teaching assignments
    path("assignments/", views.assignment_list, name="assignment_list"),
    path("assignments/create/", views.assignment_create, name="assignment_create"),
    path("assignments/<int:pk>/delete/", views.assignment_delete, name="assignment_delete"),

    # Curriculum CSV import
    path("curriculum/import/", views.curriculum_import, name="curriculum_import"),
    path("curriculum/template/", views.curriculum_template, name="curriculum_template"),
]
