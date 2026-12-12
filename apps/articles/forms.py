from django import forms

from apps.articles.models import Article
from apps.courses.forms import _Bootstrap


class ArticleForm(_Bootstrap, forms.ModelForm):
    class Meta:
        model = Article
        fields = ["title", "slug", "topic", "excerpt", "body", "cover", "author_name", "is_published"]
        widgets = {"excerpt": forms.Textarea(attrs={"rows": 2}), "body": forms.Textarea(attrs={"rows": 18})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].help_text = "ใช้ใน URL ภาษาอังกฤษตัวพิมพ์เล็กและขีดกลาง เช่น tgat-reading-tips"
        self.fields["cover"].help_text = "ไม่ใส่ก็ได้ แนะนำรูปแนวนอน (อัตราส่วน 16:9)"
        self.fields["body"].help_text = (
            "พิมพ์เป็นย่อหน้าได้เลย เว้น 1 บรรทัด = ขึ้นย่อหน้าใหม่ · ## หัวข้อใหญ่ · ### หัวข้อย่อย · "
            "- รายการ · 1. รายการเรียงเลข · > ข้อสังเกต · **ตัวหนา** · *ตัวเอียง* · [ข้อความ](https://ลิงก์)"
        )
        self.fields["is_published"].help_text = "ไม่ติ๊ก = ฉบับร่าง (เห็นเฉพาะแอดมิน)"
        self._style()

    def clean_slug(self):
        slug = self.cleaned_data["slug"].lower()
        if Article.all_objects.filter(slug=slug).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("slug นี้ถูกใช้แล้ว (อาจอยู่ในถังขยะ)")
        return slug

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if len(body) < 200:
            raise forms.ValidationError("เนื้อหาสั้นเกินไป (ควรอย่างน้อยไม่กี่ย่อหน้า)")
        return body
