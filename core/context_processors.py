"""Template context available to every page (CampusFlow branding + nav counts)."""

from django.conf import settings


def institution(request):
    """Expose CampusFlow branding, institution config, and lightweight nav badges."""
    from .models import GeneralInquiry, InstitutionConfig

    config = InstitutionConfig.get_solo()
    app_name = config.app_name
    if not app_name or "NHCE" in app_name.upper() or "NEW HORIZON" in app_name.upper():
        app_name = "CampusFlow"

    inst_name = config.name
    if not inst_name or "NHCE" in inst_name.upper() or "NEW HORIZON" in inst_name.upper():
        inst_name = settings.INSTITUTION_NAME

    inst_short = config.short_name
    if not inst_short or "NHCE" in inst_short.upper():
        inst_short = settings.INSTITUTION_SHORT_NAME

    unread_notifications_count = 0
    if getattr(request, "user", None) is not None and request.user.is_authenticated:
        try:
            from notifications.models import Notification, NotificationAudience

            read_ids = set(request.user.notification_reads.values_list("notification_id", flat=True))
            if request.user.is_student and hasattr(request.user, "student_profile"):
                student = request.user.student_profile
                candidates = Notification.objects.filter(is_published=True).exclude(
                    audience=NotificationAudience.TEACHERS
                )
                unread_notifications_count = sum(
                    1 for n in candidates[:40] if n.id not in read_ids and n.matches_student(student)
                )
            elif request.user.is_teacher:
                unread_notifications_count = (
                    Notification.objects.filter(
                        is_published=True,
                        audience__in=[NotificationAudience.ALL, NotificationAudience.TEACHERS],
                    )
                    .exclude(id__in=read_ids)
                    .count()
                )
            else:
                unread_notifications_count = (
                    Notification.objects.filter(is_published=True).exclude(id__in=read_ids).count()
                )
        except Exception:
            unread_notifications_count = 0

    return {
        "product_name": "CampusFlow",
        "product_tagline": "Smart Academic & Learning Management Platform",
        "institution": config,
        "institution_name": inst_name,
        "institution_short_name": inst_short,
        "app_name": app_name,
        "institution_tagline": config.tagline or settings.INSTITUTION_TAGLINE,
        "institution_address": config.address or settings.INSTITUTION_ADDRESS,
        "anonymous_complaint_url": config.anonymous_complaint_url or settings.ANONYMOUS_COMPLAINT_URL,
        "general_inquiry": GeneralInquiry.get_solo(),
        "payment_provider": settings.PAYMENT_PROVIDER,
        "unread_notifications_count": unread_notifications_count,
    }
