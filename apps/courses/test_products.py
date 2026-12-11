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
        card = html[html.index('class="product-card"') - 200: html.index("แฟลชการ์ด TGAT")]
        self.assertIn(SHOP, card)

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
