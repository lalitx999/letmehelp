from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.models import SoftDeleteModel

DEFAULT_AUTHOR = "ทีม Let Me Help"


class Article(SoftDeleteModel):
    """บทความความรู้ฟรี (เทคนิคเรียน/แกรมมาร์/คำศัพท์/การอ่าน/การสนทนา/เตรียมสอบ) — เนื้อหาเขียนแบบ Markdown ย่อ ดู apps/articles/render.py"""

    class Topic(models.TextChoices):
        TIPS = "tips", "เทคนิคการเรียน"
        GRAMMAR = "grammar", "แกรมมาร์"
        VOCAB = "vocab", "คำศัพท์"
        READING = "reading", "การอ่าน"
        CONVERSATION = "conversation", "การสนทนา"
        EXAM = "exam", "เตรียมสอบ"

    title = models.CharField("หัวข้อ", max_length=160)
    slug = models.SlugField("ลิงก์บทความ (slug)", max_length=100, unique=True)
    topic = models.CharField("หมวด", max_length=12, choices=Topic.choices, default=Topic.TIPS, db_index=True)
    excerpt = models.CharField("คำอธิบายสั้น", max_length=300, help_text="แสดงในรายการบทความและผลค้นหา Google (1–2 ประโยค)")
    body = models.TextField("เนื้อหา")
    cover = models.ImageField("รูปปก", upload_to="articles/", blank=True)
    author_name = models.CharField("ผู้เขียน", max_length=80, default=DEFAULT_AUTHOR)
    is_published = models.BooleanField("เผยแพร่", default=False)
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-published_at", "-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("articles:detail", args=[self.slug])

    @property
    def reading_minutes(self) -> int:
        """ประมาณเวลาอ่าน: ภาษาไทยไม่มีช่องว่างคั่นคำ จึงประมาณจากจำนวนตัวอักษร (~900 ตัว/นาที)"""
        return max(1, round(len(self.body) / 900))

    def save(self, *args, **kwargs):
        if self.is_published and not self.published_at:
            self.published_at = timezone.now()
            if "update_fields" in kwargs and kwargs["update_fields"] is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "published_at"}
        super().save(*args, **kwargs)
