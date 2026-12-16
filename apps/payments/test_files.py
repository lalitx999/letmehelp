"""ขายไฟล์ PDF บนเว็บ: สั่งซื้อ → ชำระ → ดาวน์โหลด (เฉพาะคนซื้อ) และงานหลังบ้านกับออเดอร์ไฟล์"""
import os
import tempfile
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import RequestFactory, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.core.exceptions import ActionError
from apps.core.tests import PNG, BaseCase
from apps.courses.forms import ProductForm
from apps.courses.models import Product
from apps.dashboard.services import trash_service
from apps.enrollments.models import Enrollment
from apps.notifications import tasks as notify_tasks
from apps.payments.models import Order, PaymentSlip
from apps.payments.selectors import payment_selector
from apps.payments.services import order_service, slip_verification_service
from apps.payments.services.easyslip_client import SlipData

PDF = b"%PDF-1.4 full file"
TMP = tempfile.mkdtemp(prefix="lmh-files-")


def make_product(**kw):
    data = {"kind": Product.Kind.PDF, "title": "สรุปแกรมมาร์", "price": Decimal("199"),
            "file": SimpleUploadedFile("full.pdf", PDF, content_type="application/pdf")}
    data.update(kw)
    return Product.objects.create(**data)


@override_settings(PRIVATE_MEDIA_ROOT=TMP)
class FileSaleTests(BaseCase):
    def setUp(self):
        super().setUp()
        # private_storage สร้างครั้งเดียวตอน import — ชี้ไปโฟลเดอร์ชั่วคราวระหว่างเทสต์
        from apps.core.storage import private_storage

        patcher = mock.patch.dict(private_storage.__dict__, {"location": TMP, "base_location": TMP})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.student = self.user
        self.admin = User.objects.create_user("a@x.com", "pw-12345678", full_name="A", phone="0822222222", is_staff=True)
        self.product = make_product()

    def request_for(self, user):
        request = RequestFactory().post("/")
        request.user = user
        return request

    def buy(self, user=None):
        order = order_service.get_or_create_product_order(user=user or self.student, product=self.product)
        order_service.mark_paid(order_id=order.pk)
        order.refresh_from_db()
        return order

    def test_products_page_sells_pdf_on_site_and_book_on_shopee(self):
        make_product(kind=Product.Kind.BOOK, title="หนังสือเล่ม", file="", url="https://shopee.co.th/p/1")
        make_product(title="PDF ยังไม่พร้อม", file="")
        html = self.client.get(reverse("core:products")).content.decode()
        self.assertIn(reverse("payments:checkout_product", args=[self.product.pk]), html)
        self.assertIn("https://shopee.co.th/p/1", html)
        self.assertEqual(html.count("ซื้อไฟล์ PDF"), 1)
        self.assertEqual(html.count("ซื้อใน Shopee"), 1)  # PDF ที่ยังไม่มีไฟล์ ไม่พาไปหน้าร้าน

    def test_checkout_needs_login_and_reuses_pending_order(self):
        url = reverse("payments:checkout_product", args=[self.product.pk])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 302)
        self.assertIn("/accounts/login/", r.url)
        self.client.force_login(self.student)
        self.assertContains(self.client.get(url), "ดาวน์โหลดไฟล์")
        self.client.get(url)
        order = Order.objects.get(user=self.student, product=self.product)
        self.assertIsNone(order.course_id)
        self.assertEqual(order.amount, Decimal("199"))

    def test_checkout_404_when_not_on_sale(self):
        self.client.force_login(self.student)
        for p in (make_product(title="ไม่มีราคา", price=None), make_product(title="ซ่อน", is_published=False)):
            self.assertEqual(self.client.get(reverse("payments:checkout_product", args=[p.pk])).status_code, 404)

    def test_pay_then_download_only_by_buyer(self):
        order = order_service.get_or_create_product_order(user=self.student, product=self.product)
        url = reverse("payments:download_file", args=[order.pk])
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(url).status_code, 404)  # ยังไม่จ่าย

        with self.captureOnCommitCallbacks() as callbacks:
            order_service.mark_paid(order_id=order.pk)
        self.assertEqual(len(callbacks), 2)  # อีเมลลูกค้า + แจ้งแอดมิน
        self.assertEqual(Enrollment.objects.filter(user=self.student).count(), 0)

        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertEqual(b"".join(r.streaming_content), PDF)
        self.assertContains(self.client.get(reverse("payments:my_files")), url)
        self.assertContains(self.client.get(reverse("learning:my_courses")), reverse("payments:my_files"))
        status = self.client.get(reverse("payments:order_status", args=[order.pk])).json()
        self.assertEqual(status["learn_url"], reverse("payments:my_files"))
        # ซื้อแล้วไม่ให้จ่ายซ้ำ
        self.assertRedirects(self.client.get(reverse("payments:checkout_product", args=[self.product.pk])), reverse("payments:my_files"))

        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(User.objects.create_user("o@x.com", "pw-12345678", full_name="O", phone="0833333333"))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_download_still_works_after_product_removed_from_sale(self):
        order = self.buy()
        self.product.is_published = False
        self.product.save()
        self.product.soft_delete()
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("payments:download_file", args=[order.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse("payments:my_files")), "สรุปแกรมมาร์")
        with self.assertRaises(ActionError):
            trash_service.purge("product", self.product.pk, self.request_for(self.admin))

    def test_refund_closes_download(self):
        order = self.buy()
        msg = order_service.refund_order(order, self.request_for(self.admin), revoke_access=False)
        self.assertIn("ปิดการดาวน์โหลด", msg)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("payments:download_file", args=[order.pk])).status_code, 404)

    def test_email_has_download_page_link(self):
        order = self.buy()
        mail.outbox.clear()
        notify_tasks.send_payment_success_email(order.pk)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(reverse("payments:my_files"), mail.outbox[0].body)
        self.assertIn("สรุปแกรมมาร์", mail.outbox[0].subject)

    def test_order_needs_course_or_product(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.create(user=self.student, amount=1)

    def test_dashboard_pages_and_reports_show_file_orders(self):
        order = self.buy()
        self.assertEqual(payment_selector.sales_by_course()[0]["item"], "สรุปแกรมมาร์")
        self.client.force_login(self.admin)
        for url in (
            reverse("dashboard:order_list") + "?tab=paid",
            reverse("dashboard:order_list") + "?tab=all&q=แกรมมาร์",
            reverse("dashboard:order_detail", args=[order.pk]),
            reverse("dashboard:student_detail", args=[self.student.pk]),
        ):
            self.assertContains(self.client.get(url), "สรุปแกรมมาร์", msg_prefix=url)
        for url in (reverse("dashboard:overview"), reverse("dashboard:product_list"), reverse("dashboard:order_refund", args=[order.pk])):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertNotContains(self.client.get(reverse("dashboard:order_refund", args=[order.pk])), "revoke_access")

    def test_product_form_rules(self):
        def form(kind, price="199", body=PDF):
            return ProductForm(
                {"title": "x", "kind": kind, "price": price, "is_published": "on"},
                {"file": SimpleUploadedFile("a.pdf", body, content_type="application/pdf")},
            )

        self.assertTrue(form("pdf").is_valid())
        self.assertIn("price", form("pdf", price="").errors)
        self.assertIn("file", form("book").errors)
        self.assertIn("file", form("pdf", body=b"not a pdf").errors)
        self.client.force_login(self.admin)  # เปิดฟอร์มแก้ไขสินค้าที่มีไฟล์อยู่แล้วต้องไม่พัง (private storage ไม่มี URL)
        self.assertContains(self.client.get(reverse("dashboard:product_edit", args=[self.product.pk])), "มีไฟล์อยู่แล้ว")

    def test_admin_upload_is_stored_privately(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("dashboard:product_add"), {
            "title": "อัปโหลดจากหลังบ้าน", "kind": "pdf", "price": "99", "is_published": "on",
            "file": SimpleUploadedFile("sheet.pdf", PDF, content_type="application/pdf"),
        }, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 200, r.content)
        p = Product.objects.get(title="อัปโหลดจากหลังบ้าน")
        self.assertTrue(p.sells_on_site)
        self.assertTrue(p.file.path.startswith(os.path.realpath(TMP)) or p.file.path.startswith(TMP))
        with self.assertRaises(ValueError):  # ไม่มี URL สาธารณะ
            p.file.url

    @override_settings(EASYSLIP_API_KEY="k", PROMPTPAY_BANK_ACCOUNT="", PROMPTPAY_ID="0812345678", PROMPTPAY_ACCOUNT_NAME="",
                       TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_IDS=[])
    def test_slip_upload_unlocks_download(self):
        """สลิปผ่าน (จำลอง EasySlip) → ออเดอร์ชำระแล้ว + อีเมลลูกค้า + ดาวน์โหลดได้"""
        self.client.force_login(self.student)
        self.client.get(reverse("payments:checkout_product", args=[self.product.pk]))
        order = Order.objects.get(product=self.product)
        data = SlipData("FILE-REF", Decimal("199"), [], ["xxx-xxx-5678"], {})
        with mock.patch.object(slip_verification_service, "verify_slip_image", return_value=data), \
                self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("payments:upload_slip", args=[order.pk]),
                                 {"image": SimpleUploadedFile("s.png", PNG, "image/png")})
        self.assertEqual(r.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(PaymentSlip.objects.get(order=order).status, "verified")
        self.assertEqual([m.to for m in mail.outbox], [[self.student.email]])
        self.assertEqual(self.client.get(reverse("payments:download_file", args=[order.pk])).status_code, 200)
