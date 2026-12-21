from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "market"

urlpatterns = [
    # Public
    path("", views.product_list, name="products"),
    path("<int:pk>/gura/", views.buy, name="buy"),
    path("murakoze/", views.order_done, name="order_done"),
    path("iyandikishe/", views.register, name="register"),
    # Django's ready-made login/logout pages; we only give the template.
    path("injira/", auth_views.LoginView.as_view(template_name="market/login.html"), name="login"),
    path("sohoka/", auth_views.LogoutView.as_view(), name="logout"),
    # Anyone logged in
    path("ninjiye/", views.after_login, name="after_login"),
    path("ibyo-naguze/", views.my_orders, name="my_orders"),
    path("ibyo-naguze/<int:pk>/nabibonye/", views.confirm_received, name="confirm_received"),
    path("saba-kugurisha/", views.apply, name="apply"),
    path("ubusabe/", views.seller_status, name="seller_status"),
    path("amategeko/", views.rules, name="rules"),
    # Seller only
    path("ibyanjye/", views.my_products, name="my_products"),
    path("ibyagurishijwe/", views.my_sales, name="my_sales"),
    path("ibyagurishijwe/<int:pk>/", views.update_order, name="update_order"),
    path("ongeraho/", views.add_product, name="add_product"),
    path("<int:pk>/hindura/", views.edit_product, name="edit_product"),
    path("<int:pk>/siba/", views.delete_product, name="delete_product"),
]
