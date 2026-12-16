from django.core.validators import FileExtensionValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from apps.core.models import SoftDeleteModel
from apps.core.storage import private_storage


class Category(SoftDeleteModel):
    """หมวดคอร์ส เช่น TGAT, A-Level (อนาคต: Grammar, Vocab, Conversation, Reading, เข้า ม.4)"""

    name = models.CharField("ชื่อหมวด", max_length=80)
    slug = models.SlugField(unique=True, allow_unicode=True)
    description = models.CharField(max_length=200, blank=True)
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name, allow_unicode=True)
        if self._state.adding and not self.order:
            self.order = (Category.all_objects.aggregate(m=models.Max("order"))["m"] or 0) + 1
        super().save(*args, **kwargs)


class Course(SoftDeleteModel):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="courses")
    title = models.CharField("ชื่อคอร์ส", max_length=160)
    slug = models.SlugField(unique=True, allow_unicode=True, max_length=180)
    subtitle = models.CharField("คำโปรย", max_length=220, blank=True)
    description = models.TextField("รายละเอียด", blank=True)
    thumbnail = models.ImageField("รูปปก (อัปโหลด)", upload_to="courses/", blank=True)
    # ลิงก์รูปปกจากภายนอก (https://...) หรือไฟล์ในเว็บ (/static/...) — ใช้เมื่อไม่ได้อัปโหลดรูป
    cover_url = models.CharField("ลิงก์รูปปก", max_length=500, blank=True)
    price = models.DecimalField("ราคา (บาท)", max_digits=9, decimal_places=2)
    access_days = models.PositiveIntegerField("อายุคอร์ส (วัน)", default=365)
    # ชั่วโมงเรียนที่แสดงหน้าคอร์ส: ใส่เองได้ เว้นว่าง = รวมจากความยาวคลิป (ซึ่งรู้เมื่อคลิปถูกเปิดดูแล้วเท่านั้น)
    total_hours = models.PositiveSmallIntegerField("ชั่วโมงเรียน", null=True, blank=True)
    # ราคาโปรโมชัน: ใช้ได้ถึงสิ้นวัน promo_ends_on (เวลาไทย) แล้วกลับเป็นราคาปกติเอง
    promo_price = models.DecimalField("ราคาโปรโมชัน (บาท)", max_digits=9, decimal_places=2, null=True, blank=True)
    promo_ends_on = models.DateField("โปรโมชันถึงวันที่", null=True, blank=True)
    # หนังสือเล่มจริงขายผ่านร้านภายนอก เช่น Shopee
    book_url = models.URLField("ลิงก์ซื้อหนังสือเล่ม (Shopee)", max_length=500, blank=True)
    is_published = models.BooleanField("เผยแพร่", default=False)
    is_featured = models.BooleanField("แนะนำหน้าแรก", default=False)
    # ลำดับที่แสดงบนเว็บ (น้อย = ก่อน) จัดได้ด้วยการลากในหน้า "คอร์ส" ของหลังบ้าน
    order = models.PositiveSmallIntegerField("ลำดับ", default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "-created_at"]
        indexes = [models.Index(fields=["is_published", "-created_at"])]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("courses:detail", kwargs={"slug": self.slug})

    @property
    def promo_active(self) -> bool:
        return self.promo_price is not None and self.promo_ends_on is not None and self.promo_ends_on >= timezone.localdate()

    @property
    def current_price(self):
        """ราคาที่ขายจริงตอนนี้ (โปรโมชันถ้ายังไม่หมดเขต)"""
        return self.promo_price if self.promo_active else self.price

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title, allow_unicode=True)
        # คอร์สใหม่ไปต่อท้ายรายการ (ไม่แทรกขึ้นบนสุด)
        if self._state.adding and not self.order:
            last = Course.all_objects.aggregate(m=models.Max("order"))["m"] or 0
            self.order = last + 1
        super().save(*args, **kwargs)


class Bundle(SoftDeleteModel):
    """แพ็กคู่/แพ็กรวม: ซื้อครั้งเดียวได้หลายคอร์ส สลิปผ่านแล้วเปิดสิทธิ์ทุกคอร์สพร้อมกัน
    คอร์สที่นักเรียนมีอยู่แล้วจะต่ออายุให้ (นับต่อจากวันหมดอายุเดิม)"""

    title = models.CharField("ชื่อแพ็ก", max_length=160)
    slug = models.SlugField(unique=True, allow_unicode=True, max_length=180)
    subtitle = models.CharField("คำโปรย", max_length=220, blank=True)
    courses = models.ManyToManyField(Course, related_name="bundles", verbose_name="คอร์สในแพ็ก")
    price = models.DecimalField("ราคาแพ็ก (บาท)", max_digits=9, decimal_places=2)
    access_days = models.PositiveIntegerField("อายุคอร์ส (วัน)", default=365)
    thumbnail = models.ImageField("รูปโปสเตอร์แพ็ก", upload_to="bundles/", blank=True)
    book_url = models.URLField("ลิงก์ซื้อหนังสือเล่ม (Shopee)", max_length=500, blank=True)
    is_published = models.BooleanField("เปิดขาย", default=False)
    order = models.PositiveSmallIntegerField("ลำดับ", default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("courses:bundle", kwargs={"slug": self.slug})

    def course_list(self):
        """คอร์สในแพ็ก (ไม่รวมที่อยู่ในถังขยะ) เรียงตามลำดับคอร์ส — ใช้ prefetch ถ้ามี"""
        return sorted((c for c in self.courses.all() if c.deleted_at is None), key=lambda c: (c.order, c.pk))

    @property
    def separate_total(self):
        """ราคารวมถ้าซื้อแยกทีละคอร์ส ณ วันนี้ (ใช้ราคาโปรถ้ายังไม่หมดเขต)"""
        return sum((c.current_price for c in self.course_list()), 0)

    @property
    def savings(self):
        return max(self.separate_total - self.price, 0)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title, allow_unicode=True)
        if self._state.adding and not self.order:
            self.order = (Bundle.all_objects.aggregate(m=models.Max("order"))["m"] or 0) + 1
        super().save(*args, **kwargs)


class Product(SoftDeleteModel):
    """สินค้าหน้า /products/ — ไฟล์ PDF ที่มีไฟล์ฉบับเต็ม + ราคา ขายบนเว็บ (จ่ายแล้วดาวน์โหลดได้)
    · Flashcard / หนังสือที่ต้องจัดส่ง ลิงก์ออกไปซื้อที่ Shopee"""

    class Kind(models.TextChoices):
        PDF = "pdf", "ไฟล์ PDF"
        FLASHCARD = "flashcard", "Flashcard"
        BOOK = "book", "หนังสือ"

    kind = models.CharField("หมวดสินค้า", max_length=12, choices=Kind.choices)
    title = models.CharField("ชื่อสินค้า", max_length=160)
    subtitle = models.CharField("คำโปรย", max_length=220, blank=True)
    image = models.ImageField("รูปสินค้า", upload_to="products/", blank=True)
    price = models.DecimalField("ราคา (บาท)", max_digits=9, decimal_places=2, null=True, blank=True)
    url = models.URLField("ลิงก์สินค้าใน Shopee", max_length=500, blank=True)
    sample_file = models.FileField("ไฟล์ตัวอย่าง (PDF)", upload_to="products/samples/", blank=True, validators=[FileExtensionValidator(["pdf"])])
    # ไฟล์ที่ลูกค้าจ่ายเงินซื้อ — เก็บใน private storage ไม่มี URL สาธารณะ ดาวน์โหลดผ่าน view ที่ตรวจออเดอร์เท่านั้น
    file = models.FileField(
        "ไฟล์ฉบับเต็ม (ขายบนเว็บ)", upload_to="products/files/", storage=private_storage, blank=True,
        validators=[FileExtensionValidator(["pdf"])],
    )
    is_published = models.BooleanField("แสดงบนเว็บ", default=True)
    order = models.PositiveSmallIntegerField("ลำดับ", default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "-created_at"]

    def __str__(self):
        return self.title

    @property
    def sells_on_site(self) -> bool:
        """ขายและรับเงินบนเว็บได้: เป็นไฟล์ PDF ที่อัปโหลดไฟล์ฉบับเต็มและใส่ราคาแล้ว"""
        return self.kind == self.Kind.PDF and bool(self.file) and self.price is not None

    def save(self, *args, **kwargs):
        # สินค้าใหม่ที่ไม่ได้ใส่ลำดับ ไปต่อท้ายรายการ
        if self._state.adding and not self.order:
            self.order = (Product.all_objects.aggregate(m=models.Max("order"))["m"] or 0) + 1
        super().save(*args, **kwargs)


class CoursePackage(models.Model):
    """แพ็กเกจราคาเพิ่มเติมของคอร์ส (เช่น 6 เดือน / 1 ปี / ตลอดชีพ)
    แพ็กเกจหลักคือ Course.price + Course.access_days — แพ็กเกจเหล่านี้เป็นตัวเลือกเสริม"""

    LIFETIME_DAYS = 36500  # 100 ปี ใช้แทน "ตลอดชีพ"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="packages")
    label = models.CharField("ชื่อแพ็กเกจ", max_length=60)
    days = models.PositiveIntegerField("อายุ (วัน)", help_text="ตลอดชีพใส่ 36500")
    price = models.DecimalField("ราคา (บาท)", max_digits=9, decimal_places=2)
    is_active = models.BooleanField("เปิดขาย", default=True)

    class Meta:
        ordering = ["days"]
        constraints = [models.UniqueConstraint(fields=["course", "days"], name="uniq_package_course_days")]

    def __str__(self):
        return f"{self.course_id}:{self.label}"


class Section(SoftDeleteModel):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="sections")
    title = models.CharField("ชื่อบท", max_length=160)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.course.title} · {self.title}"


class Lesson(SoftDeleteModel):
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="lessons")
    title = models.CharField("ชื่อคลิป", max_length=160)
    # เก็บเฉพาะ video id ของ YouTube (Unlisted/Private) — ไม่เก็บ URL เต็ม
    youtube_video_id = models.CharField("YouTube video ID", max_length=20)
    duration_seconds = models.PositiveIntegerField("ความยาว (วินาที)", default=0)
    order = models.PositiveSmallIntegerField(default=0)
    is_free_preview = models.BooleanField("เปิดให้ดูฟรี", default=False)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


def attachment_path(instance, filename):
    return f"lesson_files/{instance.lesson_id}/{filename}"


class LessonAttachment(models.Model):
    """ไฟล์ PDF ประกอบการเรียน — เก็บเป็นไฟล์ส่วนตัว ดาวน์โหลดได้เฉพาะผู้ที่ซื้อคอร์ส"""

    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="attachments")
    title = models.CharField(max_length=160)
    file = models.FileField(upload_to=attachment_path, storage=private_storage)

    def __str__(self):
        return self.title
