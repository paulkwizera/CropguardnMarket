from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "market"

urlpatterns = [
    # Public
    path("", views.product_list, name="products"),
    path("iyandikishe/", views.register, name="register"),
    # Django's ready-made login/logout pages; we only give the template.
    path("injira/", auth_views.LoginView.as_view(template_name="market/login.html"), name="login"),
    path("sohoka/", auth_views.LogoutView.as_view(), name="logout"),
    # Seller only
    path("ibyanjye/", views.my_products, name="my_products"),
    path("ibyagurishijwe/", views.my_sales, name="my_sales"),
    path("ongeraho/", views.add_product, name="add_product"),
    path("<int:pk>/hindura/", views.edit_product, name="edit_product"),
    path("<int:pk>/siba/", views.delete_product, name="delete_product"),
]
