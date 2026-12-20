import tempfile
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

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


class StockTests(TestCase):
    """Crops leave the stock when an order is paid, and come back if it is cancelled."""

    def setUp(self):
        seller = Seller.objects.create(name="Dad", phone="0780000000")
        self.beans = Product.objects.create(seller=seller, name="Beans", price=1200, quantity=100)

    def order(self, quantity=10, status=Order.Status.NEW):
        return Order.objects.create(
            product=self.beans, buyer_name="Aline", buyer_phone="0781111111", quantity=quantity, status=status,
        )

    def stock(self):
        self.beans.refresh_from_db()
        return self.beans.quantity

    def test_new_order_does_not_take_stock(self):
        self.order()
        self.assertEqual(self.stock(), 100)

    def test_paid_takes_stock_and_cancel_gives_it_back(self):
        order = self.order()
        order.status = Order.Status.PAID
        order.save()
        self.assertEqual(self.stock(), 90)

        order.status = Order.Status.DELIVERED  # still sold: no change
        order.save()
        self.assertEqual(self.stock(), 90)

        order.status = Order.Status.CANCELLED
        order.save()
        self.assertEqual(self.stock(), 100)

    def test_changing_quantity_of_paid_order(self):
        order = self.order(status=Order.Status.PAID)
        order.quantity = 25
        order.save()
        self.assertEqual(self.stock(), 75)

    def test_deleting_paid_order_gives_stock_back(self):
        self.order(status=Order.Status.PAID).delete()
        self.assertEqual(self.stock(), 100)

    def test_stock_never_below_zero_and_sold_out_leaves_market(self):
        self.order(quantity=150, status=Order.Status.PAID)
        self.assertEqual(self.stock(), 0)
        self.assertNotContains(self.client.get(reverse("market:products")), "Beans")


class MySalesTests(TestCase):
    """A farmer sees their own sales and money, nobody else's."""

    def setUp(self):
        user = User.objects.create(username="mugabo")
        me = Seller.objects.create(user=user, name="Mugabo", phone="0782222222")
        other = Seller.objects.create(name="Dad", phone="0780000000")
        self.tomatoes = Product.objects.create(seller=me, name="Inyanya", price=1000, quantity=100)
        self.beans = Product.objects.create(seller=other, name="Beans", price=1200, quantity=100)
        self.client.force_login(user)

    def order(self, product, quantity, status):
        Order.objects.create(product=product, buyer_name="Aline", buyer_phone="0781111111",
                             quantity=quantity, status=status)

    def test_totals(self):
        self.order(self.tomatoes, 10, Order.Status.SELLER_PAID)  # 10,000 - 5% = 9,500 paid
        self.order(self.tomatoes, 2, Order.Status.DELIVERED)     # 2,000 - 5% = 1,900 waiting
        self.order(self.tomatoes, 5, Order.Status.CANCELLED)     # counts for nothing
        response = self.client.get(reverse("market:my_sales"))
        self.assertEqual(response.context["paid_to_me"], 9500)
        self.assertEqual(response.context["waiting"], 1900)
        self.assertContains(response, "Ibyo nagurishije")

    def test_only_my_orders(self):
        self.order(self.beans, 3, Order.Status.PAID)
        response = self.client.get(reverse("market:my_sales"))
        self.assertEqual(len(response.context["orders"]), 0)
        self.assertNotContains(response, "Beans")

    def test_needs_login(self):
        self.client.logout()
        response = self.client.get(reverse("market:my_sales"))
        self.assertRedirects(response, reverse("market:login") + "?next=" + reverse("market:my_sales"))


def make_photo(size=(2400, 1600), name="inyanya.jpg", fmt="JPEG", mode="RGB", **save_options):
    """A picture made in memory, so the tests need no real files."""
    data = BytesIO()
    Image.new(mode, size, "red").save(data, fmt, **save_options)
    return SimpleUploadedFile(name, data.getvalue())


class ProductPhotoTests(TestCase):
    """The farmer adds a picture of what they sell."""

    def setUp(self):
        # Save test photos in a temporary folder, never in the real media folder.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings_override = override_settings(MEDIA_ROOT=folder.name)
        settings_override.enable()
        self.addCleanup(settings_override.disable)

        user = User.objects.create(username="mugabo")
        self.seller = Seller.objects.create(user=user, name="Mugabo", phone="0782222222")
        self.client.force_login(user)

    def send(self, url=None, **extra):
        data = {"name": "Inyanya", "unit": "kg", "price": 800, "quantity": 20, "is_available": "on"}
        return self.client.post(url or reverse("market:add_product"), {**data, **extra})

    def saved_image(self):
        with Image.open(Product.objects.get().photo.path) as image:
            image.load()
            return image

    def test_photo_is_saved_and_shown_to_buyer_and_farmer(self):
        self.assertRedirects(self.send(photo=make_photo()), reverse("market:my_products"))
        url = Product.objects.get().photo.url
        self.assertContains(self.client.get(reverse("market:products")), url)
        self.assertContains(self.client.get(reverse("market:my_products")), url)

    def test_big_photo_is_made_smaller(self):
        self.send(photo=make_photo(size=(2400, 1600)))
        self.assertEqual(self.saved_image().size, (1200, 800))

    def test_small_photo_is_not_made_bigger(self):
        self.send(photo=make_photo(size=(300, 200)))
        self.assertEqual(self.saved_image().size, (300, 200))

    def test_sideways_phone_photo_is_turned_and_hidden_details_removed(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # 6 means "turn me a quarter to stand upright"
        self.send(photo=make_photo(size=(600, 400), exif=exif))
        image = self.saved_image()
        self.assertEqual(image.size, (400, 600))
        self.assertEqual(len(image.getexif()), 0)  # phones can hide the GPS place in here

    def test_see_through_png_becomes_jpeg(self):
        self.send(photo=make_photo(name="inyanya.png", fmt="PNG", mode="RGBA"))
        self.assertEqual(self.saved_image().format, "JPEG")
        self.assertTrue(Product.objects.get().photo.name.endswith(".jpg"))

    def test_file_that_is_not_a_photo_is_refused(self):
        response = self.send(photo=SimpleUploadedFile("inyanya.jpg", b"not a photo"))
        self.assertContains(response, "Iyi dosiye si ifoto")
        self.assertFalse(Product.objects.exists())

    def test_half_sent_photo_is_refused(self):
        whole = make_photo().read()
        response = self.send(photo=SimpleUploadedFile("inyanya.jpg", whole[: len(whole) // 2]))
        self.assertContains(response, "Iyi dosiye si ifoto")
        self.assertFalse(Product.objects.exists())

    def test_too_heavy_photo_is_refused(self):
        with patch("market.forms.MAX_PHOTO_MB", 0):
            response = self.send(photo=make_photo())
        self.assertContains(response, "Ifoto iraremereye cyane")
        self.assertFalse(Product.objects.exists())

    def test_photo_is_optional(self):
        self.assertRedirects(self.send(), reverse("market:my_products"))
        self.assertContains(self.client.get(reverse("market:my_products")), "🧺")

    def test_edit_shows_keeps_and_removes_the_photo(self):
        self.send(photo=make_photo())
        product = Product.objects.get()
        old_name = product.photo.name
        edit = reverse("market:edit_product", args=[product.pk])
        self.assertContains(self.client.get(edit), f'src="{product.photo.url}"')

        self.send(edit, price=900)  # no new photo: the old one stays
        product.refresh_from_db()
        self.assertEqual((product.price, product.photo.name), (900, old_name))

        self.send(edit, **{"photo-clear": "on"})
        product.refresh_from_db()
        self.assertFalse(product.photo)

    def test_site_name(self):
        self.assertContains(self.client.get(reverse("market:products")), "CropGuard n Market")
