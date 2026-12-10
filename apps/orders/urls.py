from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("cart/", views.cart_detail, name="cart"),
    path("cart/mini/", views.cart_mini, name="cart_mini"),
    path("cart/add/", views.cart_add, name="cart_add"),
    path("cart/items/<int:item_id>/", views.cart_update, name="cart_update"),
    path("checkout/", views.checkout, name="checkout"),
    path("orders/<uuid:public_id>/", views.order_detail, name="detail"),
    path("orders/<uuid:public_id>/pay/", views.order_pay, name="pay"),
    path("orders/<uuid:public_id>/payment-status/", views.payment_status, name="payment_status"),
    path("orders/<uuid:public_id>/simulate-payment/", views.simulate_payment, name="simulate_payment"),
    path("payments/omise/webhook/", views.omise_webhook, name="omise_webhook"),
    path("address/<str:level>/", views.address_options, name="address_options"),
]
