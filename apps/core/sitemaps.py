from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from apps.articles.selectors.article_selector import articles_for_sitemap
from apps.courses.selectors.course_selector import published_courses_for_sitemap


class StaticSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return ["core:home", "core:salepage", "courses:list", "core:about", "core:free_trial", "core:guide", "core:products", "articles:list", "core:privacy", "core:terms"]

    def location(self, item):
        return reverse(item)


class CourseSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.9

    def items(self):
        return published_courses_for_sitemap()

    def lastmod(self, obj):
        return obj.updated_at


class ArticleSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.7

    def items(self):
        return articles_for_sitemap()

    def lastmod(self, obj):
        return obj.updated_at


SITEMAPS = {"static": StaticSitemap, "courses": CourseSitemap, "articles": ArticleSitemap}
