from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render

from apps.articles.models import Article
from apps.articles.render import render_article
from apps.articles.selectors import article_selector
from apps.core import seo

TOPIC_ICONS = {"tips": "star", "grammar": "spellcheck", "vocab": "book-half", "reading": "journal-text", "conversation": "chat-dots", "exam": "mortarboard"}


def _decorate(articles):
    for a in articles:
        a.icon = TOPIC_ICONS.get(a.topic, "journal-text")
    return articles


def article_list(request):
    topic = request.GET.get("topic")
    if topic not in TOPIC_ICONS:
        topic = None
    page = Paginator(article_selector.published_articles(topic), 9).get_page(request.GET.get("page"))
    _decorate(page.object_list)
    tabs = [(value, label, TOPIC_ICONS[value]) for value, label in Article.Topic.choices]
    schema = seo.graph(seo.breadcrumbs([("หน้าแรก", "/"), ("บทความ", request.path)]))
    return render(request, "articles/list.html", {"page": page, "tabs": tabs, "active_topic": topic, "schema": schema})


def article_detail(request, slug):
    article = article_selector.get_published_article(slug)
    preview = False
    if article is None:
        # แอดมินเปิดดูตัวอย่างฉบับร่างได้ (ไม่ index) · คนทั่วไปเห็นเฉพาะที่เผยแพร่แล้ว
        if request.user.is_authenticated and request.user.is_staff:
            article = Article.objects.filter(slug=slug).first()
            preview = article is not None
        if article is None:
            raise Http404
    html, toc = render_article(article.body)
    article.icon = TOPIC_ICONS.get(article.topic, "journal-text")
    cover_url = article.cover.url if article.cover else ""
    schema = seo.graph(
        seo.article(article, cover=cover_url),
        seo.breadcrumbs([("หน้าแรก", "/"), ("บทความ", "/articles/"), (article.title, request.path)]),
    )
    return render(request, "articles/detail.html", {
        "article": article, "body_html": html, "toc": toc, "preview": preview, "cover_url": cover_url,
        "related": _decorate(article_selector.related_articles(article)) if not preview else [], "schema": schema,
    })
