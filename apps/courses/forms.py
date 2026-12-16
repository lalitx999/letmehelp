from django import forms
from django.utils.text import slugify

from .models import Bundle, Category, Course, CoursePackage, Lesson, LessonAttachment, Product, Section
from .services.youtube import extract_youtube_id


SAMPLE_MAX_MB = 15
FILE_MAX_MB = 18  # nginx รับคำขอได้ 20 MB (deploy/nginx.conf) — จะเพิ่มต้องแก้ที่นั่นด้วย


class _Bootstrap:
    def _style(self):
        for f in self.fields.values():
            w = f.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = "form-check-input"
            elif isinstance(w, forms.Select):
                w.attrs["class"] = "form-select"
            else:
                w.attrs["class"] = "form-control"


class CourseForm(_Bootstrap, forms.ModelForm):
    class Meta:
        model = Course
        # เรียงให้ช่องที่เกี่ยวกันอยู่คู่กันในฟอร์ม 2 คอลัมน์: หมวด|slug · ราคา|ราคาโปร · วันสิ้นสุดโปร|อายุคอร์ส
        fields = [
            "title", "subtitle", "category", "slug", "description",
            "price", "promo_price", "promo_ends_on", "access_days", "total_hours", "thumbnail", "cover_url", "book_url", "is_published", "is_featured",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 8}), "promo_ends_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}
        labels = {"category": "หมวดคอร์ส", "slug": "ลิงก์คอร์ส (slug)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.only("id", "name")
        self.fields["promo_price"].help_text = "เว้นว่างถ้าไม่มีโปรโมชัน (ต้องต่ำกว่าราคาปกติ และระบุวันสิ้นสุดด้วย)"
        self.fields["promo_ends_on"].help_text = "ใช้ราคาโปรได้ถึงสิ้นวันนี้ แล้วกลับเป็นราคาปกติเอง"
        self.fields["book_url"].help_text = "ลิงก์สินค้าใน Shopee (ถ้ามี) จะแสดงปุ่ม 'สั่งซื้อหนังสือเล่ม' ในหน้าคอร์ส"
        self.fields["total_hours"].help_text = "แสดงในหน้าคอร์ส เช่น 12 → \"12 ชั่วโมง\" · เว้นว่าง = ระบบรวมจากความยาวคลิปให้"
        self.fields["slug"].required = False
        self.fields["slug"].help_text = "ใช้ใน URL (ภาษาอังกฤษแนะนำ เช่น tgat-english) เว้นว่างเพื่อสร้างอัตโนมัติ"
        self._style()

    def clean_slug(self):
        slug = self.cleaned_data.get("slug") or slugify(self.cleaned_data.get("title", ""), allow_unicode=True)
        if not slug:
            raise forms.ValidationError("ระบุ slug")
        if Course.all_objects.filter(slug=slug).exclude(pk=self.instance.pk).exists():  # รวมที่อยู่ในถังขยะ (slug ยังถูกจองอยู่)
            raise forms.ValidationError("slug นี้ถูกใช้แล้ว (อาจอยู่ในถังขยะ) กรุณาระบุเอง")
        return slug

    def clean_cover_url(self):
        url = self.cleaned_data.get("cover_url", "").strip()
        if url and not (url.startswith("https://") or url.startswith("http://") or url.startswith("/static/")):
            raise forms.ValidationError("ลิงก์ต้องขึ้นต้นด้วย https:// หรือ /static/")
        return url

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price < 0:
            raise forms.ValidationError("ราคาต้องไม่ติดลบ")
        return price

    def clean_book_url(self):
        url = self.cleaned_data.get("book_url", "").strip()
        if url and not url.startswith("https://"):
            raise forms.ValidationError("ลิงก์ต้องขึ้นต้นด้วย https://")
        return url

    def clean(self):
        data = super().clean()
        promo, ends, price = data.get("promo_price"), data.get("promo_ends_on"), data.get("price")
        if promo is not None:
            if promo < 0:
                self.add_error("promo_price", "ราคาโปรโมชันต้องไม่ติดลบ")
            elif price is not None and promo >= price:
                self.add_error("promo_price", "ราคาโปรโมชันต้องต่ำกว่าราคาปกติ")
            if not ends:
                self.add_error("promo_ends_on", "ระบุวันสิ้นสุดโปรโมชัน")
        elif ends:
            self.add_error("promo_price", "ระบุราคาโปรโมชัน หรือเอาวันสิ้นสุดออก")
        return data

    def clean_access_days(self):
        days = self.cleaned_data["access_days"]
        if days < 1:
            raise forms.ValidationError("อายุคอร์สต้องอย่างน้อย 1 วัน")
        return days


class SectionForm(_Bootstrap, forms.ModelForm):
    class Meta:
        model = Section
        fields = ["title", "order"]
        labels = {"title": "ชื่อบท", "order": "ลำดับ"}
        help_texts = {"order": "จัดลำดับง่ายกว่าด้วยการลากในหน้าเนื้อหาคอร์ส"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()


class LessonForm(_Bootstrap, forms.ModelForm):
    youtube_url = forms.CharField(label="ลิงก์ YouTube (Unlisted)")
    # แนบ PDF ได้ในฟอร์มเดียวกัน (ไม่บังคับ) — เพิ่มทีละไฟล์ ไฟล์เดิมยังอยู่
    pdf_file = forms.FileField(label="แนบไฟล์ PDF (ไม่บังคับ)", required=False, help_text="PDF ไม่เกิน 25MB · มีไฟล์เดิมอยู่แล้วจะเพิ่มเป็นไฟล์ใหม่")
    pdf_title = forms.CharField(label="ชื่อไฟล์ที่นักเรียนเห็น", required=False, max_length=160, help_text="เว้นว่าง = ใช้ชื่อไฟล์")

    class Meta:
        model = Lesson
        fields = ["title", "youtube_url", "order", "is_free_preview"]  # ความยาวคลิประบบเก็บเองจาก YouTube ตอนมีคนดูครั้งแรก

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["youtube_url"].initial = self.instance.youtube_video_id
        self.fields["order"].label = "ลำดับ"
        self.fields["order"].help_text = "จัดลำดับง่ายกว่าด้วยการลากในหน้าเนื้อหาคอร์ส"
        self._style()

    def clean_youtube_url(self):
        vid = extract_youtube_id(self.cleaned_data["youtube_url"])
        if not vid:
            raise forms.ValidationError("ลิงก์ YouTube ไม่ถูกต้อง")
        return vid

    def clean_pdf_file(self):
        f = self.cleaned_data.get("pdf_file")
        if f and not f.name.lower().endswith(".pdf"):
            raise forms.ValidationError("รองรับเฉพาะไฟล์ PDF")
        if f and f.size > 25 * 1024 * 1024:
            raise forms.ValidationError("ไฟล์ใหญ่เกิน 25MB")
        return f

    def save(self, commit=True):
        self.instance.youtube_video_id = self.cleaned_data["youtube_url"]
        return super().save(commit=commit)


class AttachmentForm(_Bootstrap, forms.ModelForm):
    class Meta:
        model = LessonAttachment
        fields = ["title", "file"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean_file(self):
        f = self.cleaned_data["file"]
        if not f.name.lower().endswith(".pdf"):
            raise forms.ValidationError("รองรับเฉพาะไฟล์ PDF")
        if f.size > 25 * 1024 * 1024:
            raise forms.ValidationError("ไฟล์ใหญ่เกิน 25MB")
        return f


class PackageForm(_Bootstrap, forms.ModelForm):
    class Meta:
        model = CoursePackage
        fields = ["label", "days", "price", "is_active"]

    def __init__(self, *args, **kwargs):
        self.course = kwargs.pop("course", None)
        super().__init__(*args, **kwargs)
        self._style()

    def clean_days(self):
        days = self.cleaned_data["days"]
        if days < 1:
            raise forms.ValidationError("อายุต้องอย่างน้อย 1 วัน")
        if self.course and (days == self.course.access_days or
                            CoursePackage.objects.filter(course=self.course, days=days).exclude(pk=self.instance.pk).exists()):
            raise forms.ValidationError("มีแพ็กเกจอายุนี้อยู่แล้ว (แพ็กเกจหลักใช้อายุเดียวกัน หรือซ้ำกับแพ็กเกจอื่น)")
        return days


class CategoryForm(_Bootstrap, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "slug", "description", "is_active"]
        labels = {"name": "ชื่อหมวด", "slug": "slug (ใน URL)", "description": "คำอธิบายสั้น", "is_active": "แสดงบนเว็บ"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False
        self.fields["slug"].help_text = "ภาษาอังกฤษแนะนำ เช่น tgat เว้นว่างเพื่อสร้างอัตโนมัติ"
        self._style()

    def clean_slug(self):
        slug = self.cleaned_data.get("slug") or slugify(self.cleaned_data.get("name", ""), allow_unicode=True)
        if not slug:
            raise forms.ValidationError("ระบุ slug")
        if Category.all_objects.filter(slug=slug).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("slug นี้ถูกใช้แล้ว (อาจอยู่ในถังขยะ)")
        return slug


class BundleForm(_Bootstrap, forms.ModelForm):
    class Meta:
        model = Bundle
        fields = ["title", "subtitle", "courses", "slug", "price", "access_days", "thumbnail", "book_url", "is_published"]
        widgets = {"courses": forms.CheckboxSelectMultiple}
        labels = {"slug": "ลิงก์แพ็ก (slug)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["courses"].queryset = Course.objects.only("id", "title").order_by("order", "id")
        self.fields["courses"].help_text = "เลือกอย่างน้อย 2 คอร์ส · สลิปผ่านแล้วเปิดสิทธิ์ทุกคอร์สพร้อมกัน (คอร์สที่มีอยู่แล้วจะต่ออายุให้)"
        self.fields["price"].help_text = "หน้าเว็บคำนวณ \"ประหยัด ฿...\" ให้เอง เทียบกับราคารวมถ้าซื้อแยก (ใช้ราคาโปรถ้ายังไม่หมดเขต)"
        self.fields["access_days"].help_text = "อายุของทุกคอร์สในแพ็ก เช่น 365 = 1 ปี"
        self.fields["thumbnail"].help_text = "ไม่ใส่ = ใช้โปสเตอร์ของคอร์สในแพ็กวางคู่กัน"
        self.fields["book_url"].help_text = "ลิงก์หนังสือเล่มชุดคู่ใน Shopee (ถ้ามี) จะใช้กับปุ่ม 'สั่งซื้อหนังสือเล่ม (Shopee)' ในหน้าแพ็ก · เว้นว่าง = ปุ่มพาไปหน้าร้าน Shopee แทน"
        self.fields["slug"].required = False
        self.fields["slug"].help_text = "ใช้ใน URL เช่น tgat-a-level เว้นว่างเพื่อสร้างอัตโนมัติ"
        self._style()
        self.fields["courses"].widget.attrs["class"] = "form-check-input"

    def clean_slug(self):
        slug = self.cleaned_data.get("slug") or slugify(self.cleaned_data.get("title", ""), allow_unicode=True)
        if not slug:
            raise forms.ValidationError("ระบุ slug")
        if Bundle.all_objects.filter(slug=slug).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("slug นี้ถูกใช้แล้ว (อาจอยู่ในถังขยะ) กรุณาระบุเอง")
        return slug

    def clean_book_url(self):
        url = (self.cleaned_data.get("book_url") or "").strip()
        if url and not url.startswith("https://"):
            raise forms.ValidationError("ลิงก์ต้องขึ้นต้นด้วย https://")
        return url

    def clean_courses(self):
        courses = self.cleaned_data["courses"]
        if len(courses) < 2:
            raise forms.ValidationError("แพ็กต้องมีอย่างน้อย 2 คอร์ส")
        return courses

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price <= 0:
            raise forms.ValidationError("ราคาต้องมากกว่า 0")
        return price

    def clean_access_days(self):
        days = self.cleaned_data["access_days"]
        if days < 1:
            raise forms.ValidationError("อายุคอร์สต้องอย่างน้อย 1 วัน")
        return days


class ProductForm(_Bootstrap, forms.ModelForm):
    class Meta:
        model = Product
        fields = ["title", "subtitle", "kind", "price", "file", "url", "image", "sample_file", "is_published"]
        widgets = {"file": forms.FileInput(attrs={"accept": "application/pdf"})}  # private storage ไม่มี URL ให้ลิงก์ไฟล์เดิม

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["price"].help_text = "ไฟล์ PDF ที่ขายบนเว็บต้องใส่ราคา · อย่างอื่นเว้นว่างได้"
        current = f"มีไฟล์อยู่แล้ว ({self.instance.file.name.rsplit('/', 1)[-1]}) เลือกใหม่เพื่อเปลี่ยน · " if self.instance.pk and self.instance.file else ""
        self.fields["file"].help_text = f"{current}เฉพาะหมวดไฟล์ PDF: อัปโหลดแล้วลูกค้าจ่ายเงินบนเว็บและดาวน์โหลดได้ (ไม่เกิน {FILE_MAX_MB} MB) · ไม่เปิดเป็นสาธารณะ"
        self.fields["url"].help_text = "สำหรับหนังสือ/Flashcard ที่จัดส่ง: คัดลอกลิงก์สินค้าใน Shopee · เว้นว่าง = ปุ่มพาไปหน้าร้าน Shopee แทน"
        self.fields["image"].help_text = "แนะนำรูปสี่เหลี่ยมจัตุรัส"
        self.fields["sample_file"].help_text = f"ไฟล์ PDF ตัวอย่างให้ลูกค้าดูก่อนซื้อ (ไม่เกิน {SAMPLE_MAX_MB} MB) — แสดงปุ่ม 'ดูไฟล์ตัวอย่าง' บนการ์ดสินค้า · เว้นว่าง = ไม่แสดงปุ่ม · ควรเป็นแค่บางหน้า ไม่ใช่ไฟล์เต็ม"
        self._style()

    def _clean_pdf(self, name, max_mb):
        f = self.cleaned_data.get(name)
        if f and hasattr(f, "content_type"):  # ไฟล์ที่เพิ่งอัปโหลด (ไฟล์เดิมที่เก็บไว้แล้วไม่ต้องตรวจซ้ำ)
            if f.size > max_mb * 1024 * 1024:
                raise forms.ValidationError(f"ไฟล์ใหญ่เกิน {max_mb} MB")
            head = f.read(5)
            f.seek(0)
            if head != b"%PDF-":
                raise forms.ValidationError("ไม่ใช่ไฟล์ PDF ที่ถูกต้อง")
        return f

    def clean_sample_file(self):
        return self._clean_pdf("sample_file", SAMPLE_MAX_MB)

    def clean_file(self):
        return self._clean_pdf("file", FILE_MAX_MB)

    def clean(self):
        data = super().clean()
        new_file = hasattr(data.get("file"), "content_type")
        if new_file and data.get("kind") != Product.Kind.PDF:
            self.add_error("file", "ไฟล์ฉบับเต็มใช้ได้เฉพาะหมวด “ไฟล์ PDF”")
        if data.get("kind") == Product.Kind.PDF and data.get("file") and data.get("price") is None and "price" not in self.errors:
            self.add_error("price", "ใส่ราคาเพื่อขายไฟล์บนเว็บ")
        return data

    def clean_price(self):
        price = self.cleaned_data.get("price")
        if price is not None and price <= 0:
            raise forms.ValidationError("ราคาต้องมากกว่า 0 (หรือเว้นว่าง)")
        return price

    def clean_url(self):
        url = (self.cleaned_data.get("url") or "").strip()
        if url and not url.startswith(("https://", "http://")):
            raise forms.ValidationError("ลิงก์ต้องขึ้นต้นด้วย https://")
        return url
