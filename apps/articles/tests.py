"""บทความ: เรนเดอร์ปลอดภัย · หน้าเว็บ (ฉบับร่างไม่โผล่) · SEO/ไซต์แมป · หลังบ้าน · บทความตัวอย่างจาก migration"""
import re

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.articles.models import Article
from apps.articles.render import render_article
from apps.articles.seed_data import ARTICLES
from apps.core.models import AuditLog

BODY = "## หัวข้อแรก\n\nย่อหน้าตัวอย่างที่ยาวพอสมควร " + "เนื้อหาบทความภาษาไทย " * 20 + "\n\n- ข้อหนึ่ง\n- ข้อสอง\n\n## หัวข้อสอง\n\nเนื้อหาส่วนสอง\n\n## หัวข้อสาม\n\nจบบทความ"


def make(slug="my-article", published=True, **kw):
    kw.setdefault("title", "บทความทดสอบ")
    kw.setdefault("excerpt", "คำอธิบายสั้นของบทความทดสอบ")
    return Article.objects.create(slug=slug, body=BODY, is_published=published, **kw)


class RenderTests(TestCase):
    def test_markup_and_toc(self):
        html, toc = render_article("## หัวข้อ\n\nสวัสดี **หนา** และ *เอียง*\nบรรทัดใหม่\n\n- a\n- b\n\n1. x\n2. y\n\n> หมายเหตุ\n\n### ย่อย")
        self.assertEqual(toc, [("s1", "หัวข้อ")])
        for needle in ('<h2 id="s1">', "<strong>หนา</strong>", "<em>เอียง</em>", "<br>", "<ul><li>a</li><li>b</li></ul>", "<ol><li>x</li><li>y</li></ol>", "<blockquote>", "<h3>ย่อย</h3>"):
            self.assertIn(needle, html)

    def test_escapes_html_and_blocks_unsafe_links(self):
        html, _ = render_article('<script>alert(1)</script> <img src=x onerror=alert(1)> [bad](javascript:alert(1)) [ok](https://a.com/?a=1&b=2) [in](/courses/) [proto](//evil.com)')
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)
        self.assertNotIn('href="javascript', html)
        self.assertNotIn('href="//evil', html)
        self.assertIn('href="https://a.com/?a=1&amp;b=2" target="_blank" rel="noopener noreferrer nofollow"', html)
        self.assertIn('<a href="/courses/">in</a>', html)


class PublicPageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        Article.objects.all().delete()  # ล้างบทความตัวอย่างจาก migration ให้เทสต์คุมข้อมูลเอง

    def test_topic_tabs_in_order_with_conversation_before_exam(self):
        r = self.client.get(reverse("articles:list"), {"topic": "conversation"})
        self.assertEqual([t[1] for t in r.context["tabs"]], ["เทคนิคการเรียน", "แกรมมาร์", "คำศัพท์", "การอ่าน", "การสนทนา", "เตรียมสอบ"])
        self.assertEqual(r.context["active_topic"], "conversation")

    def test_only_published_shown_and_topic_filter(self):
        make("pub", title="เรื่องที่เผยแพร่", topic="vocab")
        make("other", title="เรื่องหมวดอื่น", topic="grammar")
        make("draft", title="เรื่องฉบับร่าง", published=False)
        r = self.client.get(reverse("articles:list"))
        self.assertContains(r, "เรื่องที่เผยแพร่")
        self.assertNotContains(r, "เรื่องฉบับร่าง")
        r = self.client.get(reverse("articles:list"), {"topic": "vocab"})
        self.assertContains(r, "เรื่องที่เผยแพร่")
        self.assertNotContains(r, "เรื่องหมวดอื่น")
        self.assertContains(self.client.get(reverse("articles:list"), {"topic": "x"}), "เรื่องหมวดอื่น")  # หมวดมั่ว = ทั้งหมด

    def test_empty_list_has_friendly_message(self):
        self.assertContains(self.client.get(reverse("articles:list")), "กำลังทยอยเขียนบทความ")

    def test_detail_seo_and_ads_slot(self):
        make("seo-test", published_at=timezone.now())
        r = self.client.get(reverse("articles:detail", args=["seo-test"]))
        self.assertContains(r, "<h1")
        self.assertContains(r, '"@type":"Article"')
        self.assertContains(r, '"@type":"BreadcrumbList"')
        self.assertContains(r, 'property="og:type" content="article"')
        self.assertContains(r, "google-adsense-account")  # หน้าสาธารณะ ใช้ช่องโฆษณาเดียวกับหน้าอื่น
        self.assertContains(r, 'href="#s1"')  # สารบัญ
        self.assertNotContains(r, "noindex")

    def test_draft_is_404_for_public_and_preview_for_staff(self):
        make("secret", title="ร่างลับ", published=False)
        url = reverse("articles:detail", args=["secret"])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(User.objects.create_user("s@x.com", "pw-12345678", full_name="S", phone="0833333333"))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(User.objects.create_user("a@x.com", "pw-12345678", full_name="A", phone="0822222222", is_staff=True))
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "noindex")
        self.assertContains(r, "ตัวอย่างฉบับร่าง")
        self.assertNotContains(r, '"@type":"Article"')

    def test_deleted_article_is_gone(self):
        a = make("gone")
        a.soft_delete()
        self.assertEqual(self.client.get(reverse("articles:detail", args=["gone"])).status_code, 404)

    def test_sitemap_menu_and_home_section(self):
        make("in-map", title="บทความบนหน้าแรก")
        make("not-in-map", published=False)
        sm = self.client.get("/sitemap.xml").content.decode()
        self.assertIn("/articles/in-map/", sm)
        self.assertNotIn("not-in-map", sm)
        self.assertIn(reverse("articles:list"), sm)
        home = self.client.get(reverse("core:home"))
        self.assertContains(home, "บทความน่าอ่าน")
        self.assertContains(home, "บทความบนหน้าแรก")
        self.assertContains(home, reverse("articles:list"))

    def test_home_hides_section_without_articles(self):
        self.assertNotContains(self.client.get(reverse("core:home")), "บทความน่าอ่าน")

    def test_related_articles_prefer_same_topic(self):
        a = make("a1", topic="vocab")
        make("a2", title="เรื่องใกล้เคียง", topic="vocab")
        r = self.client.get(a.get_absolute_url())
        self.assertContains(r, "บทความอื่นที่น่าอ่าน")
        self.assertContains(r, "เรื่องใกล้เคียง")


class DashboardArticleTests(TestCase):
    def setUp(self):
        Article.objects.all().delete()
        self.admin = User.objects.create_user("a@x.com", "pw-12345678", full_name="A", phone="0822222222", is_staff=True)
        self.client.force_login(self.admin)

    def _post(self, url, **over):
        data = {"title": "หัวข้อใหม่", "slug": "new-one", "topic": "tips", "excerpt": "สั้นๆ", "body": BODY, "author_name": "ทีม Let Me Help"}
        data.update(over)
        return self.client.post(url, data, HTTP_X_REQUESTED_WITH="fetch")

    def test_pages_need_staff(self):
        self.client.force_login(User.objects.create_user("s@x.com", "pw-12345678", full_name="S", phone="0833333333"))
        self.assertNotEqual(self.client.get(reverse("dashboard:article_list")).status_code, 200)

    def test_create_as_draft_then_publish_sets_date(self):
        r = self._post(reverse("dashboard:article_add"))
        self.assertEqual(r.json()["ok"], True, r.content[:300])
        a = Article.objects.get(slug="new-one")
        self.assertFalse(a.is_published)
        self.assertIsNone(a.published_at)
        self.assertEqual(AuditLog.objects.filter(model="Article", action="create").count(), 1)
        r = self.client.post(reverse("dashboard:article_toggle", args=[a.pk]))
        self.assertEqual(r.json()["ok"], True)
        a.refresh_from_db()
        self.assertTrue(a.is_published)
        self.assertIsNotNone(a.published_at)
        first = a.published_at
        self.client.post(reverse("dashboard:article_toggle", args=[a.pk]))  # ซ่อน แล้วเผยแพร่ใหม่ ไม่เปลี่ยนวันเผยแพร่เดิม
        self.client.post(reverse("dashboard:article_toggle", args=[a.pk]))
        a.refresh_from_db()
        self.assertEqual(a.published_at, first)

    def test_slug_must_be_unique_and_body_not_too_short(self):
        make("taken")
        r = self._post(reverse("dashboard:article_add"), slug="taken")
        self.assertEqual(r.status_code, 422)
        r = self._post(reverse("dashboard:article_add"), body="สั้น")
        self.assertEqual(r.status_code, 422)
        self.assertFalse(Article.objects.filter(slug="new-one").exists())

    def test_delete_goes_to_trash_and_can_be_restored(self):
        a = make("trashme")
        self.assertEqual(self.client.post(reverse("dashboard:article_delete", args=[a.pk])).json()["ok"], True)
        self.assertFalse(Article.objects.filter(pk=a.pk).exists())
        self.assertContains(self.client.get(reverse("dashboard:trash")), "บทความ")
        r = self.client.post(reverse("dashboard:trash_restore", args=["article", a.pk]))
        self.assertEqual(r.json()["ok"], True, r.content[:200])
        self.assertTrue(Article.objects.filter(pk=a.pk).exists())

    def test_list_page_shows_articles_and_status(self):
        make("p1", title="เผยแพร่แล้วนะ")
        make("d1", title="ร่างอยู่นะ", published=False)
        r = self.client.get(reverse("dashboard:article_list"))
        self.assertContains(r, "เผยแพร่แล้วนะ")
        self.assertContains(r, "ร่างอยู่นะ")
        r = self.client.get(reverse("dashboard:article_list"), {"status": "draft"})
        self.assertContains(r, "ร่างอยู่นะ")
        self.assertNotContains(r, "เผยแพร่แล้วนะ")


class SeedArticlesTests(TestCase):
    """บทความตัวอย่างจาก migration: ต้องเป็นฉบับร่างทั้งหมด และลิงก์ภายในต้องไปถึงบทความที่มีอยู่จริง"""

    def test_seeded_as_drafts(self):
        self.assertEqual(Article.objects.filter(slug__in=[a["slug"] for a in ARTICLES]).count(), len(ARTICLES))
        self.assertFalse(Article.objects.filter(slug__in=[a["slug"] for a in ARTICLES], is_published=True).exists())

    def test_seed_content_is_valid(self):
        slugs = {a["slug"] for a in ARTICLES}
        self.assertEqual(len(slugs), len(ARTICLES))
        for a in ARTICLES:
            self.assertGreaterEqual(len(a["body"]), 1500, a["slug"])
            self.assertLessEqual(len(a["excerpt"]), 300, a["slug"])
            for target in re.findall(r"\]\(/articles/([a-z0-9-]+)/\)", a["body"]):
                self.assertIn(target, slugs, f"{a['slug']} → {target}")
            html, toc = render_article(a["body"])
            self.assertGreaterEqual(len(toc), 3, a["slug"])
            self.assertNotIn("**", html, a["slug"])  # markup หลุดไม่แปลง
            self.assertNotIn("|---|", html, a["slug"])
