"""สินค้าที่ลิงก์ไป Shopee: หน้าเว็บ · หมวด · หลังบ้าน · ถังขยะ · ปุ่ม Shopee หน้าแรก"""
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.core.models import SiteSetting
from apps.courses.models import Product

SHOP = "https://s.shopee.co.th/testshop"


@override_settings(SHOPEE_URL=SHOP)
class ProductPageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_empty_page_points_to_shop(self):
        r = self.client.get(reverse("core:products"))
        self.assertContains(r, "กำลังทยอยลงสินค้า")
        self.assertContains(r, SHOP)

    def test_tabs_filter_by_kind_and_hide_unpublished(self):
        Product.objects.create(kind="pdf", title="ชีทคำศัพท์", url="https://shopee.co.th/item-pdf", price=99)
        Product.objects.create(kind="book", title="หนังสือแกรมมาร์")
        Product.objects.create(kind="pdf", title="ยังไม่เปิดขาย", is_published=False)

        r = self.client.get(reverse("core:products"))
        self.assertContains(r, "ชีทคำศัพท์")
        self.assertContains(r, "หนังสือแกรมมาร์")
        self.assertNotContains(r, "ยังไม่เปิดขาย")
        self.assertContains(r, 'href="https://shopee.co.th/item-pdf"')

        r = self.client.get(reverse("core:products"), {"kind": "book"})
        self.assertContains(r, "หนังสือแกรมมาร์")
        self.assertNotContains(r, "ชีทคำศัพท์")

        # ค่าหมวดมั่ว = แสดงทั้งหมด
        self.assertContains(self.client.get(reverse("core:products"), {"kind": "x"}), "ชีทคำศัพท์")

    def test_product_without_link_goes_to_shop(self):
        Product.objects.create(kind="flashcard", title="แฟลชการ์ด TGAT")
        html = self.client.get(reverse("core:products")).content.decode()
        card = html[html.index('class="product-card"'):]
        self.assertIn(SHOP, card[: card.index("</div>\n")])

    def test_menu_home_button_and_sitemap(self):
        home = self.client.get(reverse("core:home"))
        self.assertContains(home, "สินค้าทั้งหมด")
        self.assertContains(home, "เลือกซื้อสินค้า")
        self.assertContains(home, SHOP)
        self.assertIn(reverse("core:products"), self.client.get("/sitemap.xml").content.decode())

    def test_shop_link_can_be_changed_in_settings(self):
        SiteSetting.objects.create(key="SHOPEE_URL", value="https://shopee.co.th/newshop")
        cache.clear()
        self.assertContains(self.client.get(reverse("core:home")), "https://shopee.co.th/newshop")


class ProductDashboardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.admin = User.objects.create_user("a@x.com", "pw-12345678", full_name="Admin", phone="0800000000", is_staff=True)

    def post_json(self, url):
        return self.client.post(url, content_type="application/json", data="{}")

    def test_only_admin_can_manage(self):
        urls = [reverse("dashboard:product_list"), reverse("dashboard:product_add")]
        student = User.objects.create_user("s@x.com", "pw-12345678", full_name="Stu", phone="0811111111")
        self.client.force_login(student)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302, url)
        self.client.force_login(self.admin)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_add_edit_hide_trash_restore(self):
        self.client.force_login(self.admin)
        data = {"title": "หนังสือ A-Level", "kind": "book", "price": "", "url": "https://shopee.co.th/item", "is_published": "on"}
        r = self.client.post(reverse("dashboard:product_add"), data, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 200, r.content)
        p = Product.objects.get()
        self.assertEqual((p.order, p.price), (1, None))

        r = self.client.post(reverse("dashboard:product_edit", args=[p.pk]), {**data, "price": "250"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 200, r.content)
        p.refresh_from_db()
        self.assertEqual(p.price, 250)
        self.assertContains(self.client.get(reverse("dashboard:product_list")), "หนังสือ A-Level")

        self.assertEqual(self.post_json(reverse("dashboard:product_toggle", args=[p.pk])).status_code, 200)
        p.refresh_from_db()
        self.assertFalse(p.is_published)

        self.assertEqual(self.post_json(reverse("dashboard:product_delete", args=[p.pk])).status_code, 200)
        self.assertFalse(Product.objects.exists())
        self.assertContains(self.client.get(reverse("dashboard:trash")), "หนังสือ A-Level")
        self.assertEqual(self.post_json(reverse("dashboard:trash_restore", args=["product", p.pk])).status_code, 200)
        self.assertTrue(Product.objects.exists())

    def test_rejects_bad_price_and_link(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("dashboard:product_add"), {"title": "x", "kind": "pdf", "price": "-1", "url": "ftp://example.com/a"},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 422)
        self.assertFalse(Product.objects.exists())


import re
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.courses.models import Bundle

PDF_BYTES = b"%PDF-1.4\n% sample\n"


@override_settings(SHOPEE_URL=SHOP)
class ProductSampleFileTests(TestCase):
    """ปุ่มไฟล์ตัวอย่างบนการ์ดสินค้า + อัปโหลดจากหลังบ้าน (PDF เท่านั้น)"""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.media = override_settings(MEDIA_ROOT=tmp)
        self.media.enable()
        self.addCleanup(self.media.disable)
        self.admin = User.objects.create_user("a@x.com", "pw-12345678", full_name="A", phone="0822222222", is_staff=True)

    def _post(self, **over):
        data = {"title": "ชีท A", "kind": "pdf", "is_published": "on"}
        data.update(over)
        return self.client.post(reverse("dashboard:product_add"), data, HTTP_X_REQUESTED_WITH="fetch")

    def test_card_shows_sample_button_separate_from_buy_link(self):
        p = Product.objects.create(kind="pdf", title="มีตัวอย่าง", url="https://shopee.co.th/item-1")
        p.sample_file.save("sample.pdf", SimpleUploadedFile("sample.pdf", PDF_BYTES), save=True)
        Product.objects.create(kind="pdf", title="ไม่มีตัวอย่าง", url="https://shopee.co.th/item-2")
        html = self.client.get(reverse("core:products")).content.decode()
        self.assertEqual(html.count("ดูไฟล์ตัวอย่าง"), 1)  # ปุ่มโผล่เฉพาะสินค้าที่มีไฟล์
        self.assertIn(p.sample_file.url, html)
        card = html[html.index("มีตัวอย่าง"): html.index("ไม่มีตัวอย่าง")]
        self.assertIn('href="https://shopee.co.th/item-1"', card)
        self.assertIsNone(re.search(r"<a [^>]*>(?:(?!</a>).)*<a ", card, re.S))  # ไม่มีลิงก์ซ้อนลิงก์

    def test_admin_uploads_pdf_sample(self):
        self.client.force_login(self.admin)
        r = self._post(sample_file=SimpleUploadedFile("s.pdf", PDF_BYTES, "application/pdf"))
        self.assertEqual(r.json()["ok"], True, r.content[:300])
        self.assertTrue(Product.objects.get(title="ชีท A").sample_file.name.startswith("products/samples/"))

    def test_rejects_non_pdf_and_fake_pdf(self):
        self.client.force_login(self.admin)
        self.assertEqual(self._post(sample_file=SimpleUploadedFile("s.exe", PDF_BYTES)).status_code, 422)
        self.assertEqual(self._post(sample_file=SimpleUploadedFile("s.pdf", b"<html>not a pdf</html>")).status_code, 422)
        self.assertFalse(Product.objects.exists())


class BundleBookButtonTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        from apps.courses.models import Category, Course

        cat = Category.objects.create(name="TGAT", slug="tgat")
        self.courses = [Course.objects.create(category=cat, title=f"C{i}", slug=f"c{i}", price=500, is_published=True) for i in (1, 2)]
        self.bundle = Bundle.objects.create(title="แพ็กทดสอบ", slug="pack", price=900, is_published=True)
        self.bundle.courses.set(self.courses)

    def test_button_uses_book_link_else_shop_else_hidden(self):
        url = reverse("courses:bundle", args=["pack"])
        with override_settings(SHOPEE_URL=SHOP):
            cache.clear()
            r = self.client.get(url)  # ยังไม่ใส่ลิงก์หนังสือ → ปุ่มพาไปหน้าร้าน
            self.assertContains(r, "สั่งซื้อหนังสือเล่ม (Shopee)")
            self.assertContains(r, f'href="{SHOP}"')
            Bundle.objects.filter(pk=self.bundle.pk).update(book_url="https://shopee.co.th/pack-book")
            r = self.client.get(url)  # ใส่ลิงก์หนังสือแล้ว → ใช้ลิงก์นั้น
            self.assertContains(r, 'href="https://shopee.co.th/pack-book"')
            self.assertNotContains(r, f'href="{SHOP}"')
        Bundle.objects.filter(pk=self.bundle.pk).update(book_url="")
        with override_settings(SHOPEE_URL=""):
            cache.clear()
            self.assertNotContains(self.client.get(url), "สั่งซื้อหนังสือเล่ม")  # ไม่มีทั้งลิงก์หนังสือและลิงก์ร้าน → ไม่โชว์ปุ่ม

    def test_dashboard_form_requires_https(self):
        admin = User.objects.create_user("a@x.com", "pw-12345678", full_name="A", phone="0822222222", is_staff=True)
        self.client.force_login(admin)
        data = {"title": "แพ็กทดสอบ", "slug": "pack", "courses": [c.pk for c in self.courses], "price": "900", "access_days": "365", "is_published": "on"}
        r = self.client.post(reverse("dashboard:bundle_edit", args=[self.bundle.pk]), {**data, "book_url": "http://shopee.co.th/x"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 422)
        r = self.client.post(reverse("dashboard:bundle_edit", args=[self.bundle.pk]), {**data, "book_url": "https://shopee.co.th/x"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["ok"], True, r.content[:300])
        self.bundle.refresh_from_db()
        self.assertEqual(self.bundle.book_url, "https://shopee.co.th/x")
