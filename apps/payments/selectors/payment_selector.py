from datetime import timedelta

from django.db.models import Count, DecimalField, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from apps.payments.models import Order, PaymentSlip


def get_user_order(user, order_id):
    return Order.objects.select_related("course", "bundle", "product").filter(pk=order_id, user=user).first()


def has_bought_product(user, product_id) -> bool:
    return Order.objects.filter(user=user, product_id=product_id, status=Order.Status.PAID).exists()


def paid_file_orders(user):
    """ไฟล์ที่ลูกค้าซื้อแล้ว (รวมสินค้าที่เลิกขาย/อยู่ถังขยะ — จ่ายแล้วยังต้องดาวน์โหลดได้)"""
    return list(
        Order.objects.filter(user=user, status=Order.Status.PAID, product__isnull=False)
        .select_related("product").order_by("-paid_at")
    )


def waiting_file_orders(user):
    return list(
        Order.objects.filter(user=user, product__isnull=False, status__in=[Order.Status.REVIEWING, Order.Status.REJECTED])
        .select_related("product").order_by("-created_at")
    )


def get_download_order(user, order_id):
    return Order.objects.select_related("product").filter(pk=order_id, user=user, status=Order.Status.PAID, product__isnull=False).first()


def latest_slip_status(order):
    return PaymentSlip.objects.filter(order=order).values("status", "reason").first()


def slips_for_review(status=None):
    qs = PaymentSlip.objects.select_related("order__user", "order__course", "order__bundle", "order__product").only(
        "id", "status", "reason", "created_at", "verified_amount", "trans_ref",
        "order__id", "order__amount", "order__status", "order__is_renewal",
        "order__user__full_name", "order__user__email", "order__user__phone",
        "order__course__title", "order__bundle__title", "order__product__title",
    )
    if status:
        qs = qs.filter(status=status)
    return qs


def sales_summary(date_from=None, date_to=None):
    qs = Order.objects.filter(status=Order.Status.PAID)
    if date_from:
        qs = qs.filter(paid_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(paid_at__date__lte=date_to)
    return qs.aggregate(
        revenue=Coalesce(Sum("amount"), 0, output_field=DecimalField()), orders=Count("id")
    )


def daily_sales(days=30):
    since = timezone.localdate() - timedelta(days=days - 1)
    return list(
        Order.objects.filter(status=Order.Status.PAID, paid_at__date__gte=since)
        .annotate(day=TruncDate("paid_at"))
        .values("day")
        .annotate(revenue=Sum("amount"), orders=Count("id"))
        .order_by("day")
    )


def sales_by_course(date_from=None, date_to=None):
    qs = Order.objects.filter(status=Order.Status.PAID)
    if date_from:
        qs = qs.filter(paid_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(paid_at__date__lte=date_to)
    return list(
        # แพ็กคู่นับแยกเป็นรายการของตัวเอง (ชื่อแพ็ก) ไม่ปนกับคอร์สแรกในแพ็ก
        qs.annotate(item=Coalesce("product__title", "bundle__title", "course__title")).values("item")
        .annotate(revenue=Sum("amount"), orders=Count("id")).order_by("-revenue")
    )


def paid_orders_for_export(date_from=None, date_to=None):
    qs = (
        Order.objects.filter(status=Order.Status.PAID)
        .annotate(item=Coalesce("product__title", "bundle__title", "course__title"))
        .values_list(
            "id", "paid_at", "user__full_name", "user__email", "user__phone", "item", "amount", "is_renewal"
        )
        .order_by("-paid_at")
    )
    if date_from:
        qs = qs.filter(paid_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(paid_at__date__lte=date_to)
    return qs


def orders_qs():
    return Order.objects.select_related("user", "course", "bundle", "product").only(
        "id", "status", "source", "amount", "duration_days", "package_label", "is_renewal", "created_at", "paid_at", "note",
        "user__id", "user__full_name", "user__email", "user__phone", "course__id", "course__title", "bundle__id", "bundle__title", "product__id", "product__title",
    )


def order_status_counts():
    return dict(Order.objects.values_list("status").annotate(n=Count("id")))


def get_order_detail(order_id):
    order = (
        Order.objects.select_related("user", "course", "bundle", "product", "created_by").prefetch_related("slips__reviewed_by").filter(pk=order_id).first()
    )
    return order


# ---- หน้า "การชำระเงิน" ของหลังบ้าน: 1 แถว = 1 ออเดอร์ พร้อมสลิปล่าสุด --------------------------------
# แท็บตามงานที่ต้องทำ (key, ชื่อ, เงื่อนไข)
PAYMENT_TABS = [
    ("review", "รอตรวจสลิป", Q(status=Order.Status.REVIEWING)),
    ("pending", "รอโอนเงิน", Q(status=Order.Status.PENDING)),
    ("paid", "ชำระแล้ว", Q(status=Order.Status.PAID)),
    ("rejected", "สลิปไม่ผ่าน", Q(status=Order.Status.REJECTED)),
    ("closed", "ยกเลิก/คืนเงิน", Q(status__in=[Order.Status.CANCELLED, Order.Status.REFUNDED])),
    ("all", "ทั้งหมด", Q()),
]


def payment_tab_counts():
    return Order.objects.aggregate(**{key: Count("id", filter=cond) for key, _, cond in PAYMENT_TABS})


def payments_qs(tab: str):
    cond = next((c for k, _, c in PAYMENT_TABS if k == tab), Q())
    latest = PaymentSlip.objects.filter(order=OuterRef("pk")).order_by("-created_at")
    return orders_qs().filter(cond).annotate(
        slip_id=Subquery(latest.values("id")[:1]),
        slip_status=Subquery(latest.values("status")[:1]),
        slip_reason=Subquery(latest.values("reason")[:1]),
        slip_amount=Subquery(latest.values("verified_amount")[:1]),
    )
