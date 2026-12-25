import logging
from functools import partial

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.core.mail import send_mail
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver, Signal

from .models import ActivityLog, LoginHistory, Profile, Student

logger = logging.getLogger(__name__)


@receiver(post_save, sender=ActivityLog)
def log_student_activity(sender, instance, created, raw, using, **kwargs):
    if created and not raw:
        transaction.on_commit(
            partial(logger.info, "student action=%s student_id=%s", instance.action, instance.student_id),
            using=using,
        )


@receiver(post_save, sender=LoginHistory)
def log_auth_activity(sender, instance, created, raw, using, **kwargs):
    if created and not raw:
        transaction.on_commit(
            partial(
                logger.info, "auth action=%s method=%s user_id=%s",
                instance.action, instance.method, instance.user_id,
            ),
            using=using,
        )


@receiver(user_login_failed)
def log_failed_login(sender, request, **kwargs):
    # The view name identifies the endpoint without exposing credentials or URL parameters.
    match = getattr(request, "resolver_match", None)
    logger.warning("auth action=LOGIN_FAILED view=%s", match.view_name if match else "unknown")


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_user_profile(sender, instance, created, raw, using, **kwargs):
    if created and not raw:
        Profile.objects.using(using).get_or_create(user=instance)


@receiver(user_logged_in)
def record_login(sender, user, **kwargs):
    LoginHistory.record(user, "LOGIN", "SESSION")


@receiver(user_logged_out)
def record_logout(sender, user, **kwargs):
    if user is not None and user.is_authenticated:
        LoginHistory.record(user, "LOGOUT", "SESSION")


@receiver(pre_save, sender=Student)
def student_before_save(sender, instance, raw, **kwargs):
    if raw:
        return

    instance.name = instance.name.strip()
    instance.email = instance.email.strip().lower()
    instance.course = instance.course.strip()


@receiver(post_save, sender=Student)
def save_student_activity(sender, instance, created, raw, using, **kwargs):
    if raw:
        return

    action = "CREATED" if created else "UPDATED"
    ActivityLog.objects.using(using).create(
        student_id=instance.pk,
        student_name=instance.name,
        action=action,
    )


@receiver(post_save, sender=Student)
def send_student_welcome_email(sender, instance, created, raw, using, **kwargs):
    if raw or not created:
        return

    student_name = instance.name
    student_email = instance.email

    def send_email():
        send_mail(
            subject="Welcome to Student Management",
            message=(
                f"Hello {student_name},\n\n"
                "Your registration was successful."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[student_email],
            fail_silently=False,
        )

    transaction.on_commit(send_email, using=using)


@receiver(post_delete, sender=Student)
def delete_student_activity(sender, instance, using, **kwargs):
    ActivityLog.objects.using(using).create(
        student_id=instance.pk,
        student_name=instance.name,
        action="DELETED",
    )


student_passed = Signal()
course_completed = Signal()


@receiver(course_completed, sender=Student)
def record_course_completion(sender, student, course, **kwargs):
    ActivityLog.objects.using(student._state.db).get_or_create(
        student_id=student.pk,
        action="COURSE_COMPLETED",
        course_name=str(course),
        defaults={"student_name": student.name},
    )
