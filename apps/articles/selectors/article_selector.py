from apps.articles.models import Article


def published_articles(topic=None):
    qs = Article.objects.filter(is_published=True).only("id", "title", "slug", "topic", "excerpt", "cover", "author_name", "published_at", "body")
    return qs.filter(topic=topic) if topic else qs


def latest_articles(limit=3):
    return list(published_articles()[:limit])


def get_published_article(slug):
    return Article.objects.filter(slug=slug, is_published=True).first()


def related_articles(article, limit=3):
    """หมวดเดียวกันก่อน แล้วเติมด้วยบทความล่าสุดอื่นๆ"""
    same = list(published_articles(article.topic).exclude(pk=article.pk)[:limit])
    if len(same) < limit:
        more = published_articles().exclude(pk__in=[article.pk, *[a.pk for a in same]])[: limit - len(same)]
        same.extend(more)
    return same


def articles_for_sitemap():
    return Article.objects.filter(is_published=True).only("slug", "updated_at")
