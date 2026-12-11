"""ลากวางจัดลำดับในหลังบ้าน: หมวดคอร์ส / แพ็กคู่ / สินค้า — บันทึกแล้วหน้าเว็บเรียงตามนั้น"""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.courses.forms import CategoryForm
from apps.courses.models import Bundle, Category, Product
from apps.courses.selectors import course_selector


class DragSortTests(TestCase):
    def setUp(self):
        cache.clear()
        admin = User.objects.create_user("a@x.com", "pw-12345678", full_name="A", phone="0822222222", is_staff=True)
        self.client.force_login(admin)

    def _make(self, kind):
        if kind == "category":
            return [Category.objects.create(name=n, slug=n) for n in ("one", "two", "three")]
        if kind == "bundle":
            return [Bundle.objects.create(title=n, slug=n, price=100, is_published=True) for n in ("one", "two", "three")]
        return [Product.objects.create(title=n, kind="book") for n in ("one", "two", "three")]

    def _public(self, kind):
        if kind == "category":
            return [c.pk for c in course_selector.list_categories()]
        if kind == "bundle":
            return list(Bundle.objects.filter(is_published=True).values_list("pk", flat=True))
        return [p.pk for p in course_selector.published_products()]

    def test_drag_saves_order_used_by_public_site(self):
        for kind in ("category", "bundle", "product"):
            with self.subTest(kind):
                items = self._make(kind)
                self.assertEqual(self._public(kind), [o.pk for o in items])  # ของใหม่ต่อท้าย
                ids = [items[2].pk, items[0].pk, items[1].pk]
                r = self.client.post(reverse(f"dashboard:{kind}_sort"), {"ids": ids}, content_type="application/json")
                self.assertEqual(r.json()["ok"], True, r.content[:300])
                self.assertEqual(self._public(kind), ids)

    def test_rejects_partial_list(self):
        for kind in ("category", "bundle", "product"):
            with self.subTest(kind):
                items = self._make(kind)
                r = self.client.post(reverse(f"dashboard:{kind}_sort"), {"ids": [items[1].pk]}, content_type="application/json")
                self.assertEqual(r.status_code, 400)
                self.assertEqual(self._public(kind), [o.pk for o in items])

    def test_list_pages_show_handle_only_in_real_order(self):
        for kind, marker in (("category", "categories"), ("bundle", "bundles"), ("product", "products")):
            with self.subTest(kind):
                self._make(kind)
                url = reverse(f"dashboard:{kind}_list")
                self.assertContains(self.client.get(url), f'data-sort="{marker}"')
                r = self.client.get(url, {"q": "o"})  # เจอ 2 รายการ
                self.assertNotContains(r, "data-sort-item")
                self.assertContains(r, "ล้างการค้นหา")

    def test_editing_does_not_move_item(self):
        items = self._make("category")
        form = CategoryForm({"name": "renamed", "slug": "two", "is_active": "on"}, instance=items[1])
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.assertEqual(self._public("category"), [o.pk for o in items])

    def test_students_cannot_sort(self):
        items = self._make("product")
        self.client.force_login(User.objects.create_user("s@x.com", "pw-12345678", full_name="S", phone="0833333333"))
        self.client.post(reverse("dashboard:product_sort"), {"ids": [o.pk for o in reversed(items)]}, content_type="application/json")
        self.assertEqual(self._public("product"), [o.pk for o in items])
