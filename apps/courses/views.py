from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render

from apps.core import seo
from apps.core.templatetags.ui import course_cover
from apps.enrollments.selectors.enrollment_selector import get_active_enrollment

from .models import Product
from .selectors import course_selector
from .services.pricing_service import packages_for


def course_list(request):
    category = request.GET.get("category")
    page = Paginator(course_selector.search_published_courses(category), 12).get_page(request.GET.get("page"))
    return render(
        request,
        "courses/list.html",
        {"page": page, "categories": course_selector.list_categories(), "active_category": category,
         "bundles": course_selector.published_bundles(category) if page.number == 1 else [],
         "schema": seo.graph(seo.item_list(page.object_list), seo.breadcrumbs([("หน้าแรก", "/"), ("คอร์สทั้งหมด", request.path)]))},
    )


PRODUCT_ICONS = {"pdf": "file-earmark-pdf", "flashcard": "card-text", "book": "book"}


def product_list(request):
    kind = request.GET.get("kind")
    if kind not in PRODUCT_ICONS:
        kind = None
    page = Paginator(course_selector.published_products(kind), 12).get_page(request.GET.get("page"))
    for product in page.object_list:
        product.icon = PRODUCT_ICONS.get(product.kind, "bag")
    tabs = [(value, label, PRODUCT_ICONS[value]) for value, label in Product.Kind.choices]
    return render(
        request, "courses/products.html",
        {"page": page, "tabs": tabs, "active_kind": kind,
         "schema": seo.graph(seo.breadcrumbs([("หน้าแรก", "/"), ("สินค้าทั้งหมด", request.path)]))},
    )


def course_detail(request, slug):
    course = course_selector.get_published_course_detail(slug)
    if course is None:
        raise Http404
    enrollment = get_active_enrollment(request.user, course.pk) if request.user.is_authenticated else None
    lessons = [l for s in course.sections.all() for l in s.lessons.all()]  # ใช้ข้อมูลที่ prefetch แล้ว ไม่ยิง query เพิ่ม
    # ชั่วโมงที่แอดมินใส่เองมาก่อน ไม่งั้นรวมความยาวคลิป (เก็บจาก YouTube ตอนเปิดดูครั้งแรก)
    total_seconds = course.total_hours * 3600 if course.total_hours else sum(l.duration_seconds or 0 for l in lessons)
    schema = seo.graph(
        seo.course(course, total_seconds=total_seconds, cover=course_cover(course)),
        seo.breadcrumbs([("หน้าแรก", "/"), ("คอร์สทั้งหมด", "/courses/"), (course.title, request.path)]),
    )
    return render(
        request, "courses/detail.html",
        {"course": course, "enrollment": enrollment, "lesson_total": len(lessons), "total_seconds": total_seconds, "packages": packages_for(course), "schema": schema,
         "bundles": course_selector.bundles_with_course(course.pk)},
    )


def bundle_detail(request, slug):
    bundle = course_selector.get_published_bundle(slug)
    if bundle is None:
        raise Http404
    schema = seo.graph(seo.breadcrumbs([("หน้าแรก", "/"), ("คอร์สทั้งหมด", "/courses/"), (bundle.title, request.path)]))
    return render(request, "courses/bundle.html", {"bundle": bundle, "courses": bundle.course_list(), "schema": schema})
