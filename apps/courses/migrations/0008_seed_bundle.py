from django.db import migrations

# แพ็กคู่ตามที่ผู้สอนแจ้ง (แก้ราคา/คอร์ส/ปิดขายได้ในหลังบ้าน เมนู "แพ็กคู่")
TITLE = "แพ็กคู่ TGAT + A-Level"


def seed(apps, schema_editor):
    Bundle = apps.get_model("courses", "Bundle")
    Course = apps.get_model("courses", "Course")
    if Bundle.objects.exists():
        return
    alive = Course.objects.filter(deleted_at__isnull=True).order_by("order", "id")
    tgat = next((c for c in alive if "tgat" in c.title.lower()), None)
    alevel = next((c for c in alive if "a-level" in c.title.lower()), None)
    if not (tgat and alevel):
        return
    b = Bundle.objects.create(
        title=TITLE, slug="tgat-a-level", subtitle="เรียนครบทั้ง TGAT และ A-Level ในราคาเดียว",
        price=1990, access_days=365, is_published=True, order=1,
    )
    b.courses.set([tgat, alevel])


class Migration(migrations.Migration):
    dependencies = [("courses", "0007_bundle")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
