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
