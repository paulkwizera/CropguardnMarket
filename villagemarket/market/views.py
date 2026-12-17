from urllib.parse import quote

from django.conf import settings
from django.shortcuts import render

from .models import Product


def product_list(request):
    """Everything for sale right now. Buyers order through WhatsApp to you."""
    products = Product.objects.filter(is_available=True, quantity__gt=0).select_related("seller")
    for product in products:
        message = f"Hello, I want to buy {product.name} ({product.price} RWF per {product.unit}). Quantity: "
        product.whatsapp_url = f"https://wa.me/{settings.MARKET_WHATSAPP}?text={quote(message)}"
    return render(request, "market/product_list.html", {"products": products})
