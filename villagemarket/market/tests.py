import tempfile
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .models import Order, Product, Seller, TaxPayment
from .phones import whatsapp_number
from .taxes import monthly_taxes


def make_seller(username=None, **details):
    """An approved seller who accepted the rules, so they can sell."""
    details = {"name": "Dad", "phone": "0780000000", "status": Seller.Status.APPROVED,
               "rules_accepted_at": timezone.now(), **details}
    if username:
        details["user"] = User.objects.create_user(username, password="ibanga123")
    return Seller.objects.create(**details)


class OrderMoneyTests(TestCase):
    def setUp(self):
        seller = make_seller()
        self.beans = Product.objects.create(seller=seller, name="Beans", price=1200, quantity=100)

    def test_tax(self):
        order = Order.objects.create(product=self.beans, buyer_name="Aline", buyer_phone="0781111111", quantity=10)
        self.assertEqual(order.unit_price, 1200)  # copied from the product
        self.assertEqual(order.total, 12000)
        self.assertEqual(order.tax, 600)  # 5%

    def test_price_change_does_not_change_old_orders(self):
        order = Order.objects.create(product=self.beans, buyer_name="Aline", buyer_phone="0781111111", quantity=1)
        self.beans.price = 2000
        self.beans.save()
        order.refresh_from_db()
        self.assertEqual(order.total, 1200)

    def test_custom_tax(self):
        order = Order.objects.create(
            product=self.beans, buyer_name="Aline", buyer_phone="0781111111",
            quantity=3, tax_percent=Decimal("10"),
        )
        self.assertEqual(order.tax, 360)

    def test_list_shows_only_available_products(self):
        Product.objects.create(seller=self.beans.seller, name="Maize", price=500, quantity=0)
        response = self.client.get(reverse("market:products"))
        self.assertContains(response, "Beans")
        self.assertNotContains(response, "Maize")


class SellerPagesTests(TestCase):
    """Sign up, add a crop with categories, and only touch your own crops."""

    def login_seller(self, username):
        seller = make_seller(username, name="Mugabo", phone="0782222222")
        self.client.force_login(seller.user)

    def test_add_product_with_two_categories(self):
        from .models import Category
        self.login_seller("mugabo")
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
        other = make_seller()
        beans = Product.objects.create(seller=other, name="Beans", price=1200, quantity=100)
        self.login_seller("mugabo")
        self.assertEqual(self.client.get(reverse("market:edit_product", args=[beans.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("market:delete_product", args=[beans.pk])).status_code, 404)

    def test_pages_need_login(self):
        response = self.client.get(reverse("market:add_product"))
        self.assertRedirects(response, reverse("market:login") + "?next=" + reverse("market:add_product"))

    def test_login_page_and_delete(self):
        self.login_seller("mugabo")
        self.client.post(reverse("market:logout"))
        response = self.client.post(reverse("market:login"), {"username": "mugabo", "password": "ibanga123"}, follow=True)
        self.assertRedirects(response, reverse("market:my_products"))
        seller = Seller.objects.get(user__username="mugabo")
        crop = Product.objects.create(seller=seller, name="Ibirayi", price=500, quantity=5)
        self.client.post(reverse("market:delete_product", args=[crop.pk]))
        self.assertFalse(Product.objects.filter(pk=crop.pk).exists())

    def test_every_page_shows_in_kinyarwanda(self):
        self.assertContains(self.client.get(reverse("market:register")), "Iyandikishe")
        self.assertContains(self.client.get(reverse("market:login")), "Injira")
        self.login_seller("mugabo")
        seller = Seller.objects.get(user__username="mugabo")
        crop = Product.objects.create(seller=seller, name="Ibirayi", price=500, quantity=5)
        self.assertContains(self.client.get(reverse("market:my_products")), "Muraho, Mugabo")
        self.assertContains(self.client.get(reverse("market:add_product")), "Ibinyamisogwe")
        self.assertContains(self.client.get(reverse("market:edit_product", args=[crop.pk])), "Hindura Ibirayi")
        self.assertContains(self.client.get(reverse("market:delete_product", args=[crop.pk])), "Yego, siba")
        self.assertContains(self.client.get(reverse("market:products")), "Baza umuhinzi kuri WhatsApp")


class StockTests(TestCase):
    """Crops leave the stock when an order is sold, and come back if it is cancelled."""

    def setUp(self):
        seller = make_seller()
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

    def test_sold_takes_stock_and_cancel_gives_it_back(self):
        order = self.order()
        order.status = Order.Status.SOLD
        order.save()
        self.assertEqual(self.stock(), 90)

        order.save()  # still sold: no change
        self.assertEqual(self.stock(), 90)

        order.status = Order.Status.CANCELLED
        order.save()
        self.assertEqual(self.stock(), 100)

    def test_changing_quantity_of_paid_order(self):
        order = self.order(status=Order.Status.SOLD)
        order.quantity = 25
        order.save()
        self.assertEqual(self.stock(), 75)

    def test_deleting_paid_order_gives_stock_back(self):
        self.order(status=Order.Status.SOLD).delete()
        self.assertEqual(self.stock(), 100)

    def test_stock_never_below_zero_and_sold_out_leaves_market(self):
        self.order(quantity=150, status=Order.Status.SOLD)
        self.assertEqual(self.stock(), 0)
        self.assertNotContains(self.client.get(reverse("market:products")), "Beans")


class MySalesTests(TestCase):
    """A farmer sees their own sales and money, nobody else's."""

    def setUp(self):
        user = User.objects.create(username="mugabo")
        me = make_seller(user=user, name="Mugabo", phone="0782222222")
        other = make_seller()
        self.tomatoes = Product.objects.create(seller=me, name="Inyanya", price=1000, quantity=100)
        self.beans = Product.objects.create(seller=other, name="Beans", price=1200, quantity=100)
        self.client.force_login(user)

    def order(self, product, quantity, status):
        Order.objects.create(product=product, buyer_name="Aline", buyer_phone="0781111111",
                             quantity=quantity, status=status)

    def test_totals(self):
        self.order(self.tomatoes, 10, Order.Status.SOLD)
        self.order(self.tomatoes, 5, Order.Status.CANCELLED)  # counts for nothing
        self.order(self.tomatoes, 5, Order.Status.NEW)        # not sold yet
        response = self.client.get(reverse("market:my_sales"))
        self.assertEqual((response.context["this_month"].sales, response.context["this_month"].tax), (10000, 500))
        self.assertEqual(response.context["owed_now"], 0)  # the month is not finished
        self.assertContains(response, "Ibyo nagurishije")

    def test_only_my_orders(self):
        self.order(self.beans, 3, Order.Status.SOLD)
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
        self.seller = make_seller(user=user, name="Mugabo", phone="0782222222")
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


class SellerApprovalTests(TestCase):
    """Anyone can ask to sell, but only the admin says yes."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings_override = override_settings(MEDIA_ROOT=folder.name)
        settings_override.enable()
        self.addCleanup(settings_override.disable)

    def register(self, username="mugabo", **extra):
        return self.client.post(reverse("market:register"), {
            "username": username, "name": "Mugabo", "password1": "ibanga123", "password2": "ibanga123", **extra,
        })

    def ask(self, **changes):
        data = {"name": "Mugabo", "phone": "0782222222", "village": "Kavumu", "about": "Inyanya, Kavumu",
                "proof_photo": make_photo(), **changes}
        return self.client.post(reverse("market:apply"), {k: v for k, v in data.items() if v is not None})

    def seller(self, **changes):
        Seller.objects.filter(user__username="mugabo").update(**changes)
        return Seller.objects.get(user__username="mugabo")

    def login_admin(self):
        self.client.force_login(User.objects.create_superuser("boss", password="ibanga123"))

    def test_new_account_is_not_a_seller(self):
        self.assertRedirects(self.register(), reverse("market:products"))
        self.assertFalse(Seller.objects.exists())
        self.assertRedirects(self.client.get(reverse("market:add_product")), reverse("market:apply"))

    def test_register_goes_back_to_the_request_but_never_to_another_site(self):
        self.assertRedirects(self.register(next=reverse("market:apply")), reverse("market:apply"))
        self.client.logout()
        self.assertRedirects(self.register("keza", next="https://evil.example/"), reverse("market:products"))

    def test_request_starts_pending_and_shows_the_admin_number(self):
        self.register()
        self.assertRedirects(self.ask(status="approved"), reverse("market:seller_status"))  # status is ignored
        self.assertEqual(self.seller().status, "pending")
        page = self.client.get(reverse("market:seller_status"))
        self.assertContains(page, "wa.me/250734890309")
        self.assertContains(page, "tel:0734890309")

    def test_request_needs_photo_story_and_real_phone(self):
        self.register()
        for changes in ({"proof_photo": None}, {"about": ""}, {"phone": "12345"}):
            with self.subTest(changes):
                self.assertEqual(self.ask(**changes).status_code, 200)
                self.assertFalse(Seller.objects.exists())

    def test_only_approved_sellers_can_open_the_product_pages(self):
        self.register()
        self.ask()
        crop = Product.objects.create(seller=self.seller(), name="Inyanya", price=500, quantity=5)
        for status in ("pending", "rejected", "suspended"):
            self.seller(status=status, rules_accepted_at=timezone.now())
            for name, args in (("my_products", []), ("add_product", []),
                               ("edit_product", [crop.pk]), ("delete_product", [crop.pk])):
                with self.subTest(status=status, page=name):
                    response = self.client.post(reverse(f"market:{name}", args=args))
                    self.assertRedirects(response, reverse("market:seller_status"))
        self.assertTrue(Product.objects.filter(pk=crop.pk).exists())

    def test_approved_seller_accepts_rules_first(self):
        self.register()
        self.ask()
        self.seller(status="approved")
        rules = reverse("market:rules")
        self.assertRedirects(self.client.get(reverse("market:add_product")), rules)
        self.client.post(rules, {"whatsapp": "0783333333"})  # did not tick the box
        self.assertIsNone(self.seller().rules_accepted_at)
        self.client.post(rules, {"whatsapp": "0783333333", "accept": "on"})
        self.assertEqual(self.seller().contact_number, "250783333333")
        self.assertEqual(self.client.get(reverse("market:add_product")).status_code, 200)

    def test_rejected_can_ask_again_but_suspended_cannot(self):
        self.register()
        self.ask()
        self.seller(status="rejected", review_note="Ifoto ntigaragara")
        self.assertContains(self.client.get(reverse("market:seller_status")), "Ifoto ntigaragara")
        self.ask(proof_photo=None)  # keeps the photo sent before
        self.assertEqual((self.seller().status, self.seller().review_note), ("pending", ""))

        self.seller(status="suspended", review_note="Umusoro")
        self.assertRedirects(self.ask(), reverse("market:seller_status"))
        self.assertEqual(self.seller().status, "suspended")

    def test_suspended_products_leave_the_market_and_come_back(self):
        seller = make_seller("mugabo")
        crop = Product.objects.create(seller=seller, name="Inyanya", price=500, quantity=5)
        buy = reverse("market:buy", args=[crop.pk])
        self.seller(status="suspended")
        self.assertNotContains(self.client.get(reverse("market:products")), "Inyanya")
        self.assertEqual(self.client.get(buy).status_code, 404)
        self.seller(status="approved")
        self.assertContains(self.client.get(reverse("market:products")), "Inyanya")
        self.assertEqual(self.client.get(buy).status_code, 200)

    def test_admin_approves_from_the_list(self):
        seller = make_seller("mugabo", status="pending")
        self.login_admin()
        self.client.post(reverse("admin:market_seller_changelist"),
                         {"action": "approve", "_selected_action": [seller.pk]})
        self.assertEqual(self.seller().status, "approved")

    def test_admin_must_give_a_reason_to_suspend(self):
        seller = make_seller("mugabo", proof_photo="proof/x.jpg")
        self.login_admin()
        url = reverse("admin:market_seller_change", args=[seller.pk])
        self.assertContains(self.client.get(url), 'src="/media/proof/x.jpg"')
        data = {"status": "suspended", "review_note": " ", "user": seller.user.pk, "name": "Dad",
                "phone": "0780000000", "village": "Kavumu",
                "products-TOTAL_FORMS": 0, "products-INITIAL_FORMS": 0}
        self.assertContains(self.client.post(url, data), "Write the reason")
        self.assertEqual(self.seller().status, "approved")
        self.client.post(url, {**data, "review_note": "Umusoro ntiwishyuwe"})
        self.assertEqual(self.seller().status, "suspended")


class BuyingTests(TestCase):
    """Anyone can buy. Only orders made while logged in are remembered for the buyer."""

    def setUp(self):
        self.seller = make_seller("mugabo", whatsapp="0783333333")
        self.crop = Product.objects.create(seller=self.seller, name="Inyanya", price=500, quantity=20)
        self.buy = reverse("market:buy", args=[self.crop.pk])

    def order(self, **changes):
        return self.client.post(self.buy, {"quantity": 3, "buyer_name": "Aline", "buyer_phone": "0781111111",
                                           "wants_delivery": "yes", "delivery_place": "Kigali", **changes})

    def test_guest_buys_and_is_sent_to_the_sellers_whatsapp(self):
        done = reverse("market:order_done")
        self.assertRedirects(self.order(), done)
        order = Order.objects.get()
        self.assertIsNone(order.buyer)
        self.assertEqual((order.total, order.status), (1500, "new"))
        self.assertContains(self.client.get(done), "wa.me/250783333333")
        # another person's browser cannot open it
        self.assertEqual(self.client_class().get(done).status_code, 404)

    def test_history_shows_only_my_own_orders(self):
        self.order(buyer_name="Guest")
        aline = User.objects.create_user("aline", first_name="Aline")
        self.client.force_login(aline)
        self.order(quantity=7)
        orders = self.client.get(reverse("market:my_orders")).context["orders"]
        self.assertEqual([(o.buyer, o.quantity) for o in orders], [(aline, 7)])
        self.client.force_login(User.objects.create_user("keza"))
        self.assertEqual(len(self.client.get(reverse("market:my_orders")).context["orders"]), 0)

    def test_history_needs_login(self):
        url = reverse("market:my_orders")
        self.assertRedirects(self.client.get(url), reverse("market:login") + "?next=" + url)

    def test_bad_orders_are_refused(self):
        for changes in ({"quantity": 21}, {"quantity": 0}, {"buyer_phone": "12"}, {"buyer_name": ""},
                        {"delivery_place": ""}, {"wants_delivery": ""}):
            with self.subTest(changes):
                self.assertEqual(self.order(**changes).status_code, 200)
        self.assertFalse(Order.objects.exists())

    def test_seller_sees_who_to_call(self):
        self.order()
        self.client.force_login(self.seller.user)
        self.assertContains(self.client.get(reverse("market:my_sales")), "0781111111")

    def test_login_sends_buyers_to_the_market(self):
        User.objects.create_user("aline", password="ibanga123")
        response = self.client.post(reverse("market:login"), {"username": "aline", "password": "ibanga123"}, follow=True)
        self.assertEqual(response.redirect_chain[-1][0], reverse("market:products"))

    def test_whatsapp_number(self):
        for text in ("078 123 4567", "+250 781 234 567", "250781234567"):
            self.assertEqual(whatsapp_number(text), "250781234567")
        for text in ("", None, "12345", "0701234567", "07812345678"):
            self.assertIsNone(whatsapp_number(text))


class ConfirmSaleTests(TestCase):
    """The seller and the buyer both say whether the sale happened."""

    def setUp(self):
        self.seller = make_seller("mugabo")
        self.aline = User.objects.create_user("aline")
        self.crop = Product.objects.create(seller=self.seller, name="Inyanya", price=1000, quantity=100)
        self.order = Order.objects.create(product=self.crop, buyer=self.aline, buyer_name="Aline",
                                          buyer_phone="0781111111", quantity=10, wants_delivery=True,
                                          delivery_place="Kigali")

    def as_seller(self, action, **data):
        self.client.force_login(self.seller.user)
        response = self.client.post(reverse("market:update_order", args=[self.order.pk]), {"action": action, **data})
        self.order.refresh_from_db()
        return response

    def as_buyer(self, user=None):
        self.client.force_login(user or self.aline)
        response = self.client.post(reverse("market:confirm_received", args=[self.order.pk]))
        self.order.refresh_from_db()
        return response

    def stock(self):
        self.crop.refresh_from_db()
        return self.crop.quantity

    def test_delivery_cost_is_paid_by_the_buyer_but_not_taxed(self):
        self.as_seller("save", delivery_cost=8000)
        self.assertEqual(self.order.status, "new")
        self.client.force_login(self.aline)
        self.assertContains(self.client.get(reverse("market:my_orders")), "18000 RWF")
        self.as_seller("sold", delivery_cost=8000)
        self.assertEqual((self.order.status, self.order.total_with_delivery, self.order.tax), ("sold", 18000, 500))

    def test_bad_delivery_cost_changes_nothing(self):
        for cost in ("-5", "abc", ""):
            with self.subTest(cost):
                self.as_seller("sold", delivery_cost=cost)
                self.assertEqual((self.order.status, self.order.delivery_cost), ("new", 0))

    def test_both_confirming_counts_once(self):
        self.as_buyer()
        self.assertTrue(self.order.needs_check)
        sold_at = self.order.sold_at
        self.as_buyer()
        self.as_seller("sold", delivery_cost=0)
        self.assertFalse(self.order.needs_check)
        self.assertEqual((self.order.sold_at, self.stock()), (sold_at, 90))
        self.assertEqual(monthly_taxes()[0].tax, 500)

    def test_seller_cannot_hide_a_sale(self):
        self.as_buyer()
        self.as_seller("cancel")  # too late: the buyer has it
        self.assertEqual(self.order.status, "sold")

    def test_buyer_can_confirm_an_order_the_seller_cancelled(self):
        self.as_seller("cancel")
        self.assertEqual((self.order.status, self.stock()), ("cancelled", 100))
        self.as_seller("sold", delivery_cost=0)  # a cancelled order stays cancelled for the seller
        self.assertEqual(self.order.status, "cancelled")
        self.as_buyer()
        self.assertEqual((self.order.status, self.order.needs_check, self.stock()), ("sold", True, 90))

    def test_other_people_cannot_touch_the_order(self):
        other = make_seller("keza")
        self.assertEqual(self.as_buyer(other.user).status_code, 404)
        self.client.force_login(other.user)
        url = reverse("market:update_order", args=[self.order.pk])
        self.assertEqual(self.client.post(url, {"action": "sold"}).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 405)  # buttons only, never a link

    def test_suspended_seller_can_still_report_sales(self):
        Seller.objects.update(status="suspended")
        self.as_seller("sold", delivery_cost=0)
        self.assertEqual(self.order.status, "sold")


class MonthlyTaxTests(TestCase):
    """5% of what was sold in a month, due by the 5th of the next one."""

    def setUp(self):
        self.seller = make_seller("mugabo")
        self.crop = Product.objects.create(seller=self.seller, name="Inyanya", price=1000, quantity=1000)
        self.url = reverse("admin:market_tax")

    def sell(self, quantity, *when, product=None):
        return Order.objects.create(product=product or self.crop, buyer_name="Aline", buyer_phone="0781111111",
                                    quantity=quantity, status=Order.Status.SOLD, delivery_cost=8000,
                                    sold_at=timezone.make_aware(datetime(*when)))

    def today(self, *day):
        """Pretend it is another day."""
        patcher = patch("market.taxes.timezone.localdate",
                        lambda value=None: timezone.localtime(value).date() if value else date(*day))
        patcher.start()
        self.addCleanup(patcher.stop)

    def login_admin(self):
        self.client.force_login(User.objects.create_superuser("boss"))

    def test_sales_are_grouped_by_month_in_kigali_time(self):
        self.sell(100, 2026, 12, 31, 23, 59)
        self.sell(20, 2027, 1, 1, 0, 1)  # still December in UTC
        rows = monthly_taxes(self.seller)
        self.assertEqual([(r.month, r.sales, r.tax) for r in rows],
                         [(date(2027, 1, 1), 20000, 1000), (date(2026, 12, 1), 100000, 5000)])

    def test_late_only_after_the_fifth(self):
        self.sell(100, 2026, 12, 10)
        for day, finished, late in (((2026, 12, 31), False, False), ((2027, 1, 1), True, False),
                                    ((2027, 1, 5), True, False), ((2027, 1, 6), True, True)):
            with self.subTest(day):
                self.today(*day)
                row = monthly_taxes()[0]
                self.assertEqual((row.finished, row.late, row.due_date), (finished, late, date(2027, 1, 5)))

    def test_admin_marks_paid_once(self):
        self.sell(100, 2026, 12, 10)
        self.today(2027, 1, 6)
        self.login_admin()
        self.assertContains(self.client.get(self.url), "LATE")
        for _ in range(2):  # a double click must not record it twice
            self.client.post(self.url, {"paid": f"{self.seller.pk}/2026-12"})
        self.assertEqual([p.amount for p in TaxPayment.objects.all()], [5000])
        self.assertFalse(monthly_taxes()[0].late)
        self.assertNotContains(self.client.get(self.url), "LATE")

    def test_unfinished_month_cannot_be_marked_paid(self):
        self.sell(100, 2026, 12, 10)
        self.today(2026, 12, 20)
        self.login_admin()
        self.client.post(self.url, {"paid": f"{self.seller.pk}/2026-12"})
        self.assertFalse(TaxPayment.objects.exists())

    def test_cancelling_a_false_sale_removes_its_tax(self):
        order = self.sell(100, 2026, 12, 10)
        order.status = Order.Status.CANCELLED
        order.save()
        self.assertEqual(monthly_taxes(), [])

    def test_seller_sees_only_their_own_tax(self):
        other = Product.objects.create(seller=make_seller("keza"), name="Beans", price=1000, quantity=100)
        self.sell(50, 2026, 12, 10, product=other)
        self.sell(100, 2026, 12, 10)
        self.today(2027, 1, 6)
        self.client.force_login(self.seller.user)
        response = self.client.get(reverse("market:my_sales"))
        self.assertEqual(response.context["owed_now"], 5000)
        self.assertContains(response, "Watinze kwishyura")

    def test_tax_page_is_for_the_admin_only(self):
        self.client.force_login(self.seller.user)
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_admin_order_and_seller_lists_open(self):
        order = self.sell(1, 2026, 12, 10)
        Order.objects.update(buyer_confirmed_at=timezone.now())
        self.login_admin()
        self.assertContains(self.client.get(reverse("admin:market_order_changelist")), "seller did not report it")
        self.assertEqual(self.client.get(reverse("admin:market_order_change", args=[order.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:market_order_add")).status_code, 200)
        self.assertContains(self.client.get(reverse("admin:market_seller_changelist")), self.url)
