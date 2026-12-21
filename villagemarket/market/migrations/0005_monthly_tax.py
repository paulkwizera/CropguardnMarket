from decimal import Decimal

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


def old_statuses_to_sold(apps, schema_editor):
    """Paid, delivered and seller-paid orders were all sales."""
    Order = apps.get_model("market", "Order")
    Order.objects.filter(status__in=["paid", "delivered", "seller_paid"]).update(
        status="sold", sold_at=models.F("created_at"), seller_confirmed_at=models.F("created_at")
    )


class Migration(migrations.Migration):
    dependencies = [("market", "0004_seller_approval_and_buyer")]

    operations = [
        migrations.RenameField("order", "commission_percent", "tax_percent"),
        migrations.AlterField(
            "order",
            "tax_percent",
            models.DecimalField(
                "Market tax (%)",
                max_digits=4,
                decimal_places=2,
                default=Decimal("5.00"),
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(50),
                ],
            ),
        ),
        migrations.AddField("order", "wants_delivery", models.BooleanField(default=False)),
        migrations.AddField(
            "order",
            "delivery_cost",
            models.PositiveIntegerField(
                "Delivery cost (RWF)", default=0, help_text="Agreed with the buyer. It is not taxed."
            ),
        ),
        migrations.AddField("order", "seller_confirmed_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("order", "buyer_confirmed_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("order", "sold_at", models.DateTimeField(blank=True, null=True)),
        migrations.RunPython(old_statuses_to_sold, migrations.RunPython.noop),
        migrations.AlterField(
            "order",
            "status",
            models.CharField(
                max_length=12,
                default="new",
                choices=[("new", "New"), ("sold", "Sold"), ("cancelled", "Cancelled")],
            ),
        ),
        migrations.CreateModel(
            "TaxPayment",
            [
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("month", models.DateField(help_text="Any day in the month the tax is for.")),
                ("amount", models.PositiveIntegerField("Amount (RWF)")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "seller",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT, related_name="tax_payments", to="market.seller"
                    ),
                ),
            ],
            options={"ordering": ["-month"]},
        ),
    ]
