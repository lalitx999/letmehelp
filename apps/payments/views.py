from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.core.decorators import staff_required
from apps.core.services import settings_service
from apps.courses.models import Bundle, Course, Product
from apps.courses.services.pricing_service import packages_for, pick_package
from apps.enrollments.models import Enrollment
from apps.enrollments.selectors.enrollment_selector import get_active_enrollment

from .forms import SlipUploadForm
from .models import Order, PaymentSlip
from .selectors import payment_selector
from .services import order_service, promptpay


@login_required
def checkout(request, slug):
    course = get_object_or_404(
        Course.objects.prefetch_related("packages").only("id", "title", "slug", "price", "promo_price", "promo_ends_on", "access_days"),
        slug=slug, is_published=True,
    )
    enrollment = get_active_enrollment(request.user, course.pk)
    package = pick_package(course, request.GET.get("days"))
    order = order_service.get_or_create_pending_order(user=request.user, course=course, package=package)
    return _render_checkout(request, order, {
        "item_title": course.title,
        "back_url": course.get_absolute_url(),
        "back_label": "กลับไปหน้าคอร์ส",
        "already_active": enrollment,
        "packages": packages_for(course),
        "selected_days": package.days,
    })


@login_required
def checkout_bundle(request, slug):
    bundle = get_object_or_404(Bundle.objects.prefetch_related("courses"), slug=slug, is_published=True)
    courses = bundle.course_list()
    if not courses:
        raise Http404
    order = order_service.get_or_create_bundle_order(user=request.user, bundle=bundle)
    # คอร์สในแพ็กที่มีสิทธิ์อยู่แล้ว → แจ้งว่าจะต่ออายุให้
    owned = list(
        Enrollment.objects.filter(user=request.user, course__in=courses, status=Enrollment.Status.ACTIVE, expires_at__gt=timezone.now())
        .select_related("course").only("expires_at", "course__title")
    )
    return _render_checkout(request, order, {
        "item_title": bundle.title,
        "back_url": bundle.get_absolute_url(),
        "back_label": "กลับไปหน้าแพ็ก",
        "bundle": bundle,
        "bundle_courses": courses,
        "owned_enrollments": owned,
    })


@login_required
def checkout_product(request, product_id):
    """ซื้อไฟล์ PDF — ซื้อแล้วพาไปหน้าไฟล์ของฉัน (ไม่ให้จ่ายซ้ำ)"""
    product = get_object_or_404(Product, pk=product_id, is_published=True)
    if payment_selector.has_bought_product(request.user, product.pk):
        return redirect("payments:my_files")
    if not product.sells_on_site:
        raise Http404
    order = order_service.get_or_create_product_order(user=request.user, product=product)
    return _render_checkout(request, order, {
        "item_title": product.title,
        "back_url": reverse("core:products"),
        "back_label": "กลับไปหน้าสินค้า",
        "product": product,
    })


@login_required
def my_files(request):
    return render(request, "payments/my_files.html", {
        "file_orders": payment_selector.paid_file_orders(request.user),
        "waiting_orders": payment_selector.waiting_file_orders(request.user),
    })


@login_required
@require_GET
def download_file(request, order_id):
    """ดาวน์โหลดได้เฉพาะเจ้าของออเดอร์ที่ชำระแล้ว"""
    order = payment_selector.get_download_order(request.user, order_id)
    if order is None or not order.product.file:
        raise Http404
    try:
        fh = order.product.file.open("rb")
    except FileNotFoundError:
        raise Http404
    return FileResponse(fh, as_attachment=True, filename=f"{order.product.title}.pdf")


def _render_checkout(request, order, ctx):
    pp_id = settings_service.get("PROMPTPAY_ID")
    try:
        qr = promptpay.qr_svg(pp_id, order.amount) if pp_id else ""
    except ValueError:  # ตั้งเลขพร้อมเพย์ผิดรูปแบบในหลังบ้าน → แสดง "ยังไม่ได้ตั้งค่าบัญชี" แทน 500
        qr = ""
    return render(request, "payments/checkout.html", {
        "order": order,
        "qr_svg": qr,
        "account_name": settings_service.get("PROMPTPAY_ACCOUNT_NAME"),
        "promptpay_id": pp_id,
        **ctx,
    })


@login_required
@require_POST
def upload_slip(request, order_id):
    """รับสลิปแบบ Ajax → ส่งตรวจเบื้องหลัง → ให้หน้าเว็บ poll สถานะ"""
    order = payment_selector.get_user_order(request.user, order_id)
    if order is None:
        raise Http404
    if order.status in (Order.Status.PAID, Order.Status.REVIEWING):
        return JsonResponse({"ok": False, "error": "ออเดอร์นี้อยู่ระหว่างตรวจสอบหรือชำระแล้ว"}, status=409)
    form = SlipUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        return JsonResponse({"ok": False, "error": form.errors["image"][0]}, status=400)
    order_service.submit_slip(order=order, image=form.cleaned_data["image"])
    return JsonResponse({"ok": True})


@login_required
@require_GET
def order_status(request, order_id):
    order = payment_selector.get_user_order(request.user, order_id)
    if order is None:
        raise Http404
    slip = payment_selector.latest_slip_status(order) or {}
    return JsonResponse(
        {
            "order_status": order.status,
            "slip_status": slip.get("status", ""),
            "reason": slip.get("reason", ""),
            "learn_url": reverse("payments:my_files" if order.product_id else "learning:my_courses") if order.status == Order.Status.PAID else "",
        }
    )


@staff_required
def slip_image(request, slip_id):
    """สลิปเป็นไฟล์ส่วนตัว: เปิดดูได้เฉพาะ staff"""
    slip = get_object_or_404(PaymentSlip.objects.only("id", "image"), pk=slip_id)
    return FileResponse(slip.image.open("rb"))
