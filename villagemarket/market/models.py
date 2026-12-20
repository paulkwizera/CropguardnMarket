from decimal import Decimal

from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

# Your cut of each sale. 5% to start; change it per order if you agree a different rate.
DEFAULT_COMMISSION = Decimal("5.00")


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

    You can add them in the admin, or they sign up themselves on the site.
    """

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
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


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


class Order(models.Model):
    """A buyer wants some of a product. The buyer pays you; you pay the seller minus commission."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        PAID = "paid", "Paid"
        DELIVERED = "delivered", "Delivered"
        SELLER_PAID = "seller_paid", "Seller paid (done)"
        CANCELLED = "cancelled", "Cancelled"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="orders")
    buyer_name = models.CharField(max_length=100)
    buyer_phone = models.CharField(max_length=20)
    delivery_place = models.CharField(max_length=150, blank=True)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    # Copied from the product when the order is made, so later price changes don't affect it.
    unit_price = models.PositiveIntegerField(
        "Unit price (RWF)", blank=True, help_text="Leave empty to use the product's current price."
    )
    commission_percent = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=DEFAULT_COMMISSION,
        validators=[MinValueValidator(0), MaxValueValidator(50)],
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.buyer_name}: {self.quantity} {self.product.unit} {self.product.name}"

    # Statuses where the crops have left the farmer's stock.
    # NEW is not here: the buyer might not pay. CANCELLED is not here: the sale didn't happen.
    STOCK_TAKEN = [Status.PAID, Status.DELIVERED, Status.SELLER_PAID]

    @property
    def takes_stock(self):
        return self.status in self.STOCK_TAKEN

    def save(self, *args, **kwargs):
        if self.unit_price is None:
            self.unit_price = self.product.price

        # How the order looked BEFORE this change (None if it is brand new).
        old = Order.objects.filter(pk=self.pk).first() if self.pk else None

        super().save(*args, **kwargs)

        # Keep the stock right in two steps:
        # 1. Undo what the old version took (e.g. it was Paid, now it is Cancelled).
        if old and old.takes_stock:
            old.product.quantity += old.quantity
            old.product.save(update_fields=["quantity"])
        # 2. Take what this version needs (e.g. it was New, now it is Paid).
        if self.takes_stock:
            product = Product.objects.get(pk=self.product_id)  # fresh copy, step 1 may have changed it
            product.quantity = max(0, product.quantity - self.quantity)  # never below zero
            product.save(update_fields=["quantity"])

    def delete(self, *args, **kwargs):
        # Deleting a paid order gives the crops back to the farmer's stock.
        if self.takes_stock:
            product = Product.objects.get(pk=self.product_id)
            product.quantity += self.quantity
            product.save(update_fields=["quantity"])
        return super().delete(*args, **kwargs)

    @property
    def total(self):
        """What the buyer pays (RWF)."""
        return self.quantity * self.unit_price

    @property
    def commission(self):
        """What you earn (RWF), rounded to the nearest franc."""
        return round(self.total * self.commission_percent / 100)

    @property
    def seller_payout(self):
        """What you send to the farmer (RWF)."""
        return self.total - self.commission
