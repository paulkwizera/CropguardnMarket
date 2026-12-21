from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils import timezone

from .phones import whatsapp_number

# The market tax on each sale. Sellers pay it once a month (see taxes.py).
TAX_PERCENT = Decimal("5.00")


class Category(models.Model):
    """A kind of crop, e.g. Imboga (vegetables) or Imbuto (fruits).

    MANY-TO-MANY: one product can be in many categories,
    and one category holds many products. See Product.categories below.
    """

    name = models.CharField(max_length=50, unique=True)

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Seller(models.Model):
    """A farmer who sells through the market (e.g. Dad).

    They ask to sell on the site, and the admin approves them (see Status).
    You can also add them yourself in the admin.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"        # asked to sell, waiting for the admin
        APPROVED = "approved", "Approved"     # can sell
        REJECTED = "rejected", "Rejected"     # said no; they can fix the request and ask again
        SUSPENDED = "suspended", "Suspended"  # was selling, stopped for now (e.g. market tax not paid)

    # ONE-TO-ONE: each seller has exactly one login account,
    # and each login account belongs to at most one seller.
    # null=True because sellers you added before this field existed have no account.
    user = models.OneToOneField(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="seller",  # lets you write request.user.seller
    )
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, help_text="MoMo number, e.g. 078 123 4567")
    village = models.CharField(max_length=100, default="Kavumu")

    # The request to sell: what the farmer sends so the admin can check them.
    about = models.TextField("What they grow, and where", blank=True)
    proof_photo = models.ImageField("Photo of their crops", upload_to="proof/", blank=True)

    # The admin's decision. Everyone starts as pending.
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    review_note = models.TextField(
        "Reason", blank=True, help_text="The seller sees this. Needed when you reject or suspend."
    )

    # Filled in by the seller after approval, on the rules page.
    whatsapp = models.CharField(
        "WhatsApp number", max_length=20, blank=True, help_text="Buyers message this. Empty = use the phone number."
    )
    rules_accepted_at = models.DateTimeField(null=True, blank=True)

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    @property
    def contact_number(self):
        """The number buyers message: the seller's own, or the market's if theirs is not usable."""
        return whatsapp_number(self.whatsapp) or whatsapp_number(self.phone) or settings.MARKET_WHATSAPP


class Product(models.Model):
    """Something a seller has for sale right now, e.g. 10 sacks of beans."""

    class Unit(models.TextChoices):
        # The first value is saved in the database; the second is what people see.
        KG = "kg", "ikilo"
        SACK = "sack", "umufuka"
        BUNCH = "bunch", "igitoki"  # bananas
        TRAY = "tray", "ikarito"  # eggs
        LITRE = "litre", "litiro"  # milk
        PIECE = "piece", "igice"

    seller = models.ForeignKey(Seller, on_delete=models.CASCADE, related_name="products")
    name = models.CharField(max_length=80, help_text="e.g. Beans, Irish potatoes, Bananas")
    # MANY-TO-MANY: Django makes a hidden join table (market_product_categories)
    # with two columns: product_id and category_id.
    categories = models.ManyToManyField(Category, blank=True, related_name="products")
    description = models.TextField(blank=True)
    photo = models.ImageField(upload_to="products/", blank=True)
    unit = models.CharField(max_length=10, choices=Unit.choices, default=Unit.KG)
    price = models.PositiveIntegerField("Price per unit (RWF)")
    quantity = models.PositiveIntegerField("Quantity available")
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.quantity} {self.unit}) by {self.seller}"

    @classmethod
    def on_market(cls):
        """What buyers can see and buy: in stock, and from an approved seller."""
        return cls.objects.filter(
            is_available=True, quantity__gt=0, seller__status=Seller.Status.APPROVED
        ).select_related("seller")


class Order(models.Model):
    """A buyer wants some of a product. They pay the seller directly; the seller pays market tax monthly."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        SOLD = "sold", "Sold"  # the seller or the buyer confirmed it, so it is taxed
        CANCELLED = "cancelled", "Cancelled"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="orders")
    # Who bought it, if they were logged in. Empty for a guest, so a guest has no history.
    buyer = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders")
    buyer_name = models.CharField(max_length=100)
    buyer_phone = models.CharField(max_length=20)
    wants_delivery = models.BooleanField(default=False)
    delivery_place = models.CharField(max_length=150, blank=True)
    delivery_cost = models.PositiveIntegerField(
        "Delivery cost (RWF)", default=0, help_text="Agreed with the buyer. It is not taxed."
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    # Copied from the product when the order is made, so later price changes don't affect it.
    unit_price = models.PositiveIntegerField(
        "Unit price (RWF)", blank=True, help_text="Leave empty to use the product's current price."
    )
    tax_percent = models.DecimalField(
        "Market tax (%)",
        max_digits=4,
        decimal_places=2,
        default=TAX_PERCENT,
        validators=[MinValueValidator(0), MaxValueValidator(50)],
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    # Both sides say the sale happened. One is enough to count it.
    seller_confirmed_at = models.DateTimeField(null=True, blank=True)
    buyer_confirmed_at = models.DateTimeField(null=True, blank=True)
    # When it became sold: this decides which month's tax it belongs to.
    sold_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.buyer_name}: {self.quantity} {self.product.unit} {self.product.name}"

    @property
    def buyer_status(self):
        """The status in Kinyarwanda, for buyers and sellers."""
        return {
            self.Status.NEW: "Bitegereje",
            self.Status.SOLD: "Byaguzwe",
            self.Status.CANCELLED: "Byahagaritswe",
        }[self.status]

    @property
    def takes_stock(self):
        """Only a sold order takes crops from the farmer's stock."""
        return self.status == self.Status.SOLD

    @property
    def needs_check(self):
        """The buyer says they got it, but the seller did not report the sale."""
        return self.status == self.Status.SOLD and bool(self.buyer_confirmed_at) and not self.seller_confirmed_at

    def confirm_by_seller(self):
        self.seller_confirmed_at = timezone.now()
        self.status = self.Status.SOLD
        self.save()

    def confirm_by_buyer(self):
        self.buyer_confirmed_at = timezone.now()
        self.status = self.Status.SOLD
        self.save()

    @transaction.atomic  # the order and the stock change together, or not at all
    def save(self, *args, **kwargs):
        if self.unit_price is None:
            self.unit_price = self.product.price

        # Keep the first confirmation date, so a sale never moves to another month.
        if self.status != self.Status.SOLD:
            self.sold_at = None
        elif self.sold_at is None:
            self.sold_at = timezone.now()

        # How the order looked BEFORE this change (None if it is brand new).
        old = Order.objects.filter(pk=self.pk).first() if self.pk else None

        super().save(*args, **kwargs)

        # Keep the stock right in two steps:
        # 1. Undo what the old version took (e.g. it was Sold, now it is Cancelled).
        if old and old.takes_stock:
            old.product.quantity += old.quantity
            old.product.save(update_fields=["quantity"])
        # 2. Take what this version needs (e.g. it was New, now it is Sold).
        if self.takes_stock:
            product = Product.objects.get(pk=self.product_id)  # fresh copy, step 1 may have changed it
            product.quantity = max(0, product.quantity - self.quantity)  # never below zero
            product.save(update_fields=["quantity"])

    def delete(self, *args, **kwargs):
        # Deleting a sold order gives the crops back to the farmer's stock.
        if self.takes_stock:
            product = Product.objects.get(pk=self.product_id)
            product.quantity += self.quantity
            product.save(update_fields=["quantity"])
        return super().delete(*args, **kwargs)

    @property
    def total(self):
        """The price of the crops, without delivery (RWF)."""
        return self.quantity * self.unit_price

    @property
    def total_with_delivery(self):
        """What the buyer pays the seller (RWF)."""
        return self.total + self.delivery_cost

    @property
    def tax(self):
        """Market tax on the crops, not on delivery (RWF), rounded to the nearest franc."""
        return round(self.total * self.tax_percent / 100)


class TaxPayment(models.Model):
    """Market tax a seller has paid you for one month."""

    seller = models.ForeignKey(Seller, on_delete=models.PROTECT, related_name="tax_payments")
    month = models.DateField(help_text="Any day in the month the tax is for.")
    amount = models.PositiveIntegerField("Amount (RWF)")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-month"]

    def __str__(self):
        return f"{self.seller}: {self.amount} RWF for {self.month:%m/%Y}"

    def save(self, *args, **kwargs):
        self.month = self.month.replace(day=1)  # always store the 1st
        super().save(*args, **kwargs)
