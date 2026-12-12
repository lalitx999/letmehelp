"""จัดการบทความจากหลังบ้าน — ทุกการเขียนมีบันทึกประวัติ · ลบ = ถังขยะ (กู้คืนได้)"""
from apps.articles.models import Article
from apps.core.services import audit_service


def save_article(form, request):
    created = form.instance.pk is None
    article = form.save()
    audit_service.log(request=request, action="create" if created else "update", obj=article, changes={} if created else audit_service.form_changes(form))
    return article


def toggle_article(article: Article, request):
    article.is_published = not article.is_published
    article.save(update_fields=["is_published"])
    audit_service.log(request=request, action="update", obj=article, changes={"is_published": [not article.is_published, article.is_published]})
    return "เผยแพร่บทความแล้ว" if article.is_published else "เปลี่ยนเป็นฉบับร่างแล้ว (ซ่อนจากหน้าเว็บ)"


def delete_article(article: Article, request):
    article.is_published = False
    article.save(update_fields=["is_published"])
    article.soft_delete()
    audit_service.log(request=request, action="delete", obj=article)
    return "ย้ายบทความไปถังขยะแล้ว"
