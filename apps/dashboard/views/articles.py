"""หลังบ้าน: บทความ — view บางๆ รับ request → เรียก service → ตอบ"""
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.articles.forms import ArticleForm
from apps.articles.models import Article
from apps.articles.services import article_service as svc
from apps.core.decorators import staff_required
from apps.dashboard.crud import json_action, modal_form
from apps.dashboard.selectors.list_params import paginate


@staff_required
def article_list(request):
    def status(qs, v):
        return qs.filter(is_published=(v == "published"))

    ls = paginate(request, Article.objects.all(), search=("title", "slug", "excerpt"), filters={"topic": "topic", "status": status},
                  sorts={"new": ("-created_at",), "title": ("title",)}, default_sort="new", per_page=30)
    return render(request, "dashboard/article_list.html", {"ls": ls, "filters_ui": [
        ("topic", "หมวด", Article.Topic.choices),
        ("status", "สถานะ", [("published", "เผยแพร่แล้ว"), ("draft", "ฉบับร่าง")]),
    ]})


@staff_required
def article_form(request, article_id=None):
    article = get_object_or_404(Article, pk=article_id) if article_id else None
    form = ArticleForm(request.POST or None, request.FILES or None, instance=article)
    return modal_form(request, form, save=lambda f: svc.save_article(f, request),
                      title="แก้ไขบทความ" if article else "เขียนบทความใหม่", ok_message="บันทึกบทความแล้ว", back=reverse("dashboard:article_list"))


@json_action
def article_toggle(request, article_id):
    return svc.toggle_article(get_object_or_404(Article, pk=article_id), request)


@json_action
def article_delete(request, article_id):
    return svc.delete_article(get_object_or_404(Article, pk=article_id), request)
