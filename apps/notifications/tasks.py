import logging

from celery import shared_task
from django.utils import timezone

from apps.enrollments.selectors.enrollment_selector import expiring_enrollments
from apps.enrollments.services.enrollment_service import expire_overdue

from .models import NotificationLog
from .services import email_service, telegram_service

logger = logging.getLogger(__name__)


@shared_task(autoretry_for=(telegram_service.TelegramError,), retry_backoff=True, max_retries=3)
def notify_admins(text: str):
    return telegram_service.push_to_admins(text)


@shared_task(autoretry_for=(telegram_service.TelegramError,), retry_backoff=True, max_retries=3)
def notify_slip_submitted(slip_id: int):
    """แจ้งแอดมินหลังตรวจสลิป: รูปสลิป + รายละเอียดออเดอร์ + ผลตรวจ + ลิงก์ไปหน้าตรวจสลิป (ข้อความเดียว)"""
    if not telegram_service.enabled():
        return 0
    import os

    from django.conf import settings
    from django.urls import reverse

    from apps.payments.models import PaymentSlip

    slip = PaymentSlip.objects.select_related("order__user", "order__course", "order__bundle", "order__product").get(pk=slip_id)
    order, user = slip.order, slip.order.user
    package = order.package_label or (f"{order.duration_days} วัน" if order.duration_days else "")
    result = {
        PaymentSlip.Status.VERIFIED: "✅ ผ่านอัตโนมัติ — " + ("เปิดให้ดาวน์โหลดแล้ว" if order.product_id else "เปิดสิทธิ์เรียนแล้ว"),
        PaymentSlip.Status.MANUAL_REVIEW: f"⚠️ รอแอดมินตรวจ — {slip.reason}",
        PaymentSlip.Status.REJECTED: f"❌ ไม่ผ่าน — {slip.reason}",
    }.get(slip.status, "⏳ กำลังตรวจสลิป")
    lines = [
        f"🧾 สลิปใหม่ · ออเดอร์ #{order.pk}" + (" (ต่ออายุ)" if order.is_renewal else ""),
        f"👤 {user.full_name}",
        f"📧 {user.email}",
        f"📞 {user.phone}",
        f"📚 {order.title}" + (f" · {package}" if package else ""),
        f"💰 ยอดที่ต้องชำระ: ฿{order.amount:,.2f}",
        f"⏰ {timezone.localtime(slip.created_at):%d/%m/%Y %H:%M}",
        "",
        result,
        f"🔗 ตรวจสลิปในหลังบ้าน: {settings.SITE_URL}{reverse('dashboard:slip_list')}",
    ]
    try:
        with slip.image.open("rb") as fh:
            photo = fh.read()
    except OSError:
        photo = b""
    return telegram_service.push_photo_to_admins(photo, "\n".join(lines), os.path.basename(slip.image.name) or "slip.jpg")


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def send_payment_success_email(order_id: int):
    from apps.enrollments.models import Enrollment
    from apps.payments.models import Order

    order = Order.objects.select_related("user", "course", "bundle", "product").get(pk=order_id)
    if order.product_id:
        email_service.send_file_purchase(email=order.user.email, name=order.user.full_name, title=order.title)
        return
    # แพ็กคู่: แจ้งวันหมดอายุที่ใกล้สุดในบรรดาคอร์สของแพ็ก
    expires = min(
        Enrollment.objects.filter(user_id=order.user_id, course__in=order.courses()).values_list("expires_at", flat=True),
        default=None,
    )
    if expires:
        email_service.send_payment_success(
            email=order.user.email, name=order.user.full_name, course_title=order.title, expires_at=expires
        )


@shared_task
def process_enrollment_expiry():
    """รันเป็นรอบ (Celery beat): ปิดสิทธิ์ที่หมดอายุ (bulk) + ส่งอีเมลเตือนล่วงหน้า"""
    expired = expire_overdue()
    sent = 0
    from apps.core.services import settings_service

    for days in settings_service.reminder_days():
        kind = f"expiry_{days}d"
        candidates = list(expiring_enrollments(days))
        if not candidates:
            continue
        # คัดคนที่เคยเตือนรอบนี้แล้วออกด้วย query เดียว แล้วบันทึก log แบบ bulk
        # (ignore_conflicts + unique constraint กันซ้ำอีกชั้น — beat รันทีละรอบอยู่แล้ว)
        already = set(
            NotificationLog.objects.filter(kind=kind, enrollment__in=candidates).values_list("enrollment_id", "expires_at_snapshot")
        )
        fresh = [e for e in candidates if (e.pk, e.expires_at) not in already]
        NotificationLog.objects.bulk_create(
            [NotificationLog(enrollment=e, kind=kind, expires_at_snapshot=e.expires_at) for e in fresh], ignore_conflicts=True
        )
        for enr in fresh:
            send_expiry_email.delay(enr.pk, days)
        sent += len(fresh)
    return {"expired": expired, "reminders_queued": sent}


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def send_expiry_email(enrollment_id: int, days_left: int):
    from apps.enrollments.models import Enrollment

    enr = Enrollment.objects.select_related("user", "course").only(
        "id", "expires_at", "user__email", "user__full_name", "course__title", "course__slug"
    ).get(pk=enrollment_id)
    email_service.send_expiry_reminder(
        email=enr.user.email,
        name=enr.user.full_name,
        course_title=enr.course.title,
        course_slug=enr.course.slug,
        expires_at=timezone.localtime(enr.expires_at),
        days_left=days_left,
    )


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def send_broadcast_batch(user_ids, subject: str, message: str, include_staff: bool = False):
    """อีเมลประกาศ 1 ชุด: เปิดการเชื่อมต่อ SMTP ครั้งเดียวแล้วส่งทั้งชุด (ทักชื่อผู้รับรายคน)"""
    from django.conf import settings
    from django.core.mail import EmailMessage, get_connection

    from apps.accounts.models import User

    from .services.broadcast_service import render_body

    users = User.objects.filter(pk__in=user_ids, is_active=True).only("email", "full_name")
    if not include_staff:
        users = users.filter(is_staff=False)
    msgs = [EmailMessage(subject, render_body(u.full_name, message), settings.DEFAULT_FROM_EMAIL, [u.email]) for u in users]
    if msgs:
        with get_connection() as conn:
            conn.send_messages(msgs)
    return len(msgs)


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def send_set_password_email(user_id: int):
    """นักเรียนที่แอดมินนำเข้า: ส่งลิงก์ตั้งรหัสผ่านครั้งแรก (ใช้กลไกลืมรหัสผ่านของ Django)"""
    from apps.accounts.models import User

    from .services.email_service import send_set_password

    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user:
        send_set_password(user)
