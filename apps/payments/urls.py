from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("checkout/bundle/<str:slug>/", views.checkout_bundle, name="checkout_bundle"),
    path("checkout/file/<int:product_id>/", views.checkout_product, name="checkout_product"),
    path("checkout/<str:slug>/", views.checkout, name="checkout"),
    path("files/", views.my_files, name="my_files"),
    path("orders/<int:order_id>/download/", views.download_file, name="download_file"),
    path("orders/<int:order_id>/slip/", views.upload_slip, name="upload_slip"),
    path("orders/<int:order_id>/status/", views.order_status, name="order_status"),
    path("slips/<int:slip_id>/image/", views.slip_image, name="slip_image"),
]
