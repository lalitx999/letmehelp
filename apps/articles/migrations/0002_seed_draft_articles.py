"""บทความตัวอย่าง 8 เรื่อง สร้างเป็นฉบับร่าง (ไม่แสดงบนเว็บจนกว่าแอดมินจะตรวจและกดเผยแพร่) — สร้างเฉพาะเมื่อยังไม่มีบทความเลย"""
from django.db import migrations

from apps.articles.seed_data import ARTICLES


def seed(apps, schema_editor):
    Article = apps.get_model("articles", "Article")
    if Article.objects.exists():
        return
    for a in ARTICLES:
        Article.objects.create(slug=a["slug"], title=a["title"], topic=a["topic"], excerpt=a["excerpt"], body=a["body"], is_published=False)


class Migration(migrations.Migration):
    dependencies = [("articles", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
