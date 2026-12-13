from django.urls import path
from django.views.generic import RedirectView

from apps.courses import views as course_views

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("free-trial/", views.free_trial, name="free_trial"),
    path("guide/", views.guide, name="guide"),
    path("salepage/", views.salepage, name="salepage"),
    path("products/", course_views.product_list, name="products"),
    path("about/", views.about, name="about"),
    path("llms.txt", views.llms_txt, name="llms"),
    path("llms-full.txt", views.llms_full_txt, name="llms_full"),
    path("llm.txt", RedirectView.as_view(pattern_name="core:llms", permanent=True)),
    path("llm-full.txt", RedirectView.as_view(pattern_name="core:llms_full", permanent=True)),
    path("privacy/", views.privacy, name="privacy"),
    path("terms/", views.terms, name="terms"),
    path("robots.txt", views.robots_txt, name="robots"),
    path("ads.txt", views.ads_txt, name="ads_txt"),
    path("googleba8cfb64b6729ff3.html", views.google_verification, name="google_verification"),
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("sw.js", views.service_worker, name="sw"),
    path("offline/", views.offline, name="offline"),
]
