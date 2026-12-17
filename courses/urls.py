from django.urls import path

from . import views

app_name = "courses"

urlpatterns = [
    # Catalogue & Details
    path("catalogue/", views.catalogue, name="catalogue"),
    path("<int:pk>/", views.course_detail, name="detail"),

    # Enrolment & Simulated Payment Gateway
    path("<int:pk>/enrol/", views.enrol, name="enrol"),
    path("<int:pk>/checkout/", views.checkout, name="checkout"),
    path("payments/<int:payment_pk>/receipt/", views.payment_receipt, name="payment_receipt"),

    # My Courses, Sequential Module Learning & Assessments (no manual completion URL)
    path("my/", views.my_courses, name="my_courses"),
    path("<int:pk>/learn/", views.learn, name="learn"),
    path("<int:pk>/refund/", views.request_refund, name="request_refund"),
    path("<int:pk>/certificate/", views.download_certificate, name="download_certificate"),
    path("certificates/<int:cert_pk>/download/", views.download_certificate_by_id, name="download_certificate_by_id"),
    path("<int:pk>/modules/<int:module_pk>/", views.module_detail, name="module_detail"),
    path("<int:pk>/modules/<int:module_pk>/material-complete/", views.complete_material, name="complete_material"),
    path("<int:pk>/modules/<int:module_pk>/test/", views.module_test, name="module_test"),
    path("<int:pk>/modules/<int:module_pk>/attempts/<int:attempt_pk>/", views.attempt_result, name="attempt_result"),

    # Faculty & Admin Management
    path("manage/", views.manage, name="manage"),
    path("manage/create/", views.create_course, name="create"),
    path("manage/<int:pk>/edit/", views.edit_course, name="edit"),
    path("manage/<int:pk>/modules/", views.manage_modules, name="manage_modules"),
    path("manage/<int:pk>/modules/<int:module_pk>/edit/", views.edit_module, name="edit_module"),
    path("manage/<int:pk>/modules/<int:module_pk>/questions/", views.manage_questions, name="manage_questions"),
    path("manage/<int:pk>/modules/<int:module_pk>/questions/<int:question_pk>/delete/", views.delete_question, name="delete_question"),
    path("manage/<int:pk>/modules/<int:module_pk>/resources/add/", views.add_resource, name="add_resource"),
    path("manage/<int:pk>/modules/<int:module_pk>/delete/", views.delete_module, name="delete_module"),
    path("manage/<int:pk>/resources/<int:resource_pk>/delete/", views.delete_resource, name="delete_resource"),
    path("manage/progress/", views.progress_overview, name="progress_overview"),
    path("manage/payments/", views.admin_payments, name="admin_payments"),
    path("manage/refunds/", views.admin_refunds, name="admin_refunds"),
    path("manage/refunds/<int:refund_pk>/retry/", views.admin_refund_retry, name="admin_refund_retry"),
    path("manage/certificates/", views.admin_certificates, name="admin_certificates"),
    path("webhooks/refund/", views.refund_webhook, name="refund_webhook"),
]
