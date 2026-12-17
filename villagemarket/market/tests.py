from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Order, Product, Seller


class OrderMoneyTests(TestCase):
    def setUp(self):
        seller = Seller.objects.create(name="Dad", phone="0780000000")
        self.beans = Product.objects.create(seller=seller, name="Beans", price=1200, quantity=100)

    def test_commission_and_payout(self):
        order = Order.objects.create(product=self.beans, buyer_name="Aline", buyer_phone="0781111111", quantity=10)
        self.assertEqual(order.unit_price, 1200)  # copied from the product
        self.assertEqual(order.total, 12000)
        self.assertEqual(order.commission, 600)  # 5%
        self.assertEqual(order.seller_payout, 11400)

    def test_price_change_does_not_change_old_orders(self):
        order = Order.objects.create(product=self.beans, buyer_name="Aline", buyer_phone="0781111111", quantity=1)
        self.beans.price = 2000
        self.beans.save()
        order.refresh_from_db()
        self.assertEqual(order.total, 1200)

    def test_custom_commission(self):
        order = Order.objects.create(
            product=self.beans, buyer_name="Aline", buyer_phone="0781111111",
            quantity=3, commission_percent=Decimal("10"),
        )
        self.assertEqual(order.commission, 360)

    def test_list_shows_only_available_products(self):
        Product.objects.create(seller=self.beans.seller, name="Maize", price=500, quantity=0)
        response = self.client.get(reverse("market:products"))
        self.assertContains(response, "Beans")
        self.assertNotContains(response, "Maize")


class SellerPagesTests(TestCase):
    """Sign up, add a crop with categories, and only touch your own crops."""

    def register(self, username):
        return self.client.post(reverse("market:register"), {
            "username": username, "password1": "ibanga123", "password2": "ibanga123",
            "name": "Mugabo", "phone": "0782222222", "village": "Kavumu",
        })

    def test_register_makes_user_and_seller_linked_one_to_one(self):
        response = self.register("mugabo")
        self.assertRedirects(response, reverse("market:my_products"))
        seller = Seller.objects.get(user__username="mugabo")
        self.assertEqual(seller.user.seller, seller)  # both directions of the one-to-one

    def test_add_product_with_two_categories(self):
        from .models import Category
        self.register("mugabo")
        imboga = Category.objects.get(name="Imboga")
        imbuto = Category.objects.get(name="Imbuto")
        response = self.client.post(reverse("market:add_product"), {
            "name": "Inyanya", "categories": [imboga.id, imbuto.id], "unit": "kg",
            "price": 800, "quantity": 20, "is_available": "on",
        })
        self.assertRedirects(response, reverse("market:my_products"))
        product = Product.objects.get(name="Inyanya")
        self.assertEqual(product.seller.user.username, "mugabo")
        self.assertEqual(set(product.categories.all()), {imboga, imbuto})
        # filtering the market by a category (many-to-many query)
        self.assertContains(self.client.get(reverse("market:products"), {"category": imbuto.id}), "Inyanya")
        self.assertNotContains(self.client.get(reverse("market:products"), {"category": imbuto.id}), "Beans")

    def test_cannot_edit_or_delete_another_sellers_product(self):
        other = Seller.objects.create(name="Dad", phone="0780000000")
        beans = Product.objects.create(seller=other, name="Beans", price=1200, quantity=100)
        self.register("mugabo")
        self.assertEqual(self.client.get(reverse("market:edit_product", args=[beans.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("market:delete_product", args=[beans.pk])).status_code, 404)

    def test_pages_need_login(self):
        response = self.client.get(reverse("market:add_product"))
        self.assertRedirects(response, reverse("market:login") + "?next=" + reverse("market:add_product"))

    def test_login_page_and_delete(self):
        self.register("mugabo")
        self.client.post(reverse("market:logout"))
        response = self.client.post(reverse("market:login"), {"username": "mugabo", "password": "ibanga123"})
        self.assertRedirects(response, reverse("market:my_products"))
        seller = Seller.objects.get(user__username="mugabo")
        crop = Product.objects.create(seller=seller, name="Ibirayi", price=500, quantity=5)
        self.client.post(reverse("market:delete_product", args=[crop.pk]))
        self.assertFalse(Product.objects.filter(pk=crop.pk).exists())

    def test_every_page_shows_in_kinyarwanda(self):
        self.assertContains(self.client.get(reverse("market:register")), "Iyandikishe nk'umuhinzi")
        self.assertContains(self.client.get(reverse("market:login")), "Injira")
        self.register("mugabo")
        seller = Seller.objects.get(user__username="mugabo")
        crop = Product.objects.create(seller=seller, name="Ibirayi", price=500, quantity=5)
        self.assertContains(self.client.get(reverse("market:my_products")), "Muraho, Mugabo")
        self.assertContains(self.client.get(reverse("market:add_product")), "Ibinyamisogwe")
        self.assertContains(self.client.get(reverse("market:edit_product", args=[crop.pk])), "Hindura Ibirayi")
        self.assertContains(self.client.get(reverse("market:delete_product", args=[crop.pk])), "Yego, siba")
        self.assertContains(self.client.get(reverse("market:products")), "Gura kuri WhatsApp")
