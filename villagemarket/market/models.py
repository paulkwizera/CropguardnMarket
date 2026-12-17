from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

# Your cut of each sale. 5% to start; change it per order if you agree a different rate.
DEFAULT_COMMISSION = Decimal("5.00")


class Seller(models.Model):
    """A farmer who sells through the market (e.g. Dad). You add them in the admin."""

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
        KG = "kg", "kg"
        SACK = "sack", "sack"
        BUNCH = "bunch", "bunch"  # bananas
        TRAY = "tray", "tray"  # eggs
        LITRE = "litre", "litre"  # milk
        PIECE = "piece", "piece"

    seller = models.ForeignKey(Seller, on_delete=models.CASCADE, related_name="products")
    name = models.CharField(max_length=80, help_text="e.g. Beans, Irish potatoes, Bananas")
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

    def save(self, *args, **kwargs):
        if self.unit_price is None:
            self.unit_price = self.product.price
        super().save(*args, **kwargs)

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
