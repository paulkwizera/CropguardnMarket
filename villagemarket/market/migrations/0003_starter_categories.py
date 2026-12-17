"""Adds the first crop categories, so sellers have something to tick.

This is a "data migration": it adds rows, not columns.
You can add more categories later in the admin (/admin/market/category/).
"""

from django.db import migrations

STARTER_CATEGORIES = [
    "Imboga",                # vegetables
    "Imbuto",                # fruits
    "Ibinyamisogwe",         # beans, peas, soya
    "Ibinyampeke",           # maize, sorghum, rice, wheat
    "Ibinyabijumba",         # potatoes, cassava, sweet potatoes
    "Ibikomoka ku matungo",  # milk, eggs, meat
]


def add_categories(apps, schema_editor):
    Category = apps.get_model("market", "Category")
    for name in STARTER_CATEGORIES:
        Category.objects.get_or_create(name=name)


def remove_categories(apps, schema_editor):
    Category = apps.get_model("market", "Category")
    Category.objects.filter(name__in=STARTER_CATEGORIES).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("market", "0002_category_seller_user_alter_product_unit_and_more"),
    ]

    operations = [
        migrations.RunPython(add_categories, remove_categories),
    ]
