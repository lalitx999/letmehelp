from django.urls import path

from . import views

app_name = "courses"

urlpatterns = [
    path("", views.course_list, name="list"),
    path("bundle/<str:slug>/", views.bundle_detail, name="bundle"),
    path("<str:slug>/", views.course_detail, name="detail"),
]
