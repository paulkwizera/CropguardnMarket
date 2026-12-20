from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404, redirect, render

from .forms import ProductForm, RegisterForm
from .models import Category, Order, Product, Seller


# ---------------------------------------------------------------
# Pages anyone can see
# ---------------------------------------------------------------

def product_list(request):
    """Everything for sale right now. Buyers order through WhatsApp to you."""
    products = Product.objects.filter(is_available=True, quantity__gt=0).select_related("seller")

    # MANY-TO-MANY in a query: ?category=3 in the address shows only that category.
    chosen = request.GET.get("category")
    if chosen:
        products = products.filter(categories__id=chosen)

    for product in products:
        message = (
            f"Muraho, ndashaka kugura {product.name} "
            f"({product.price} RWF kuri {product.get_unit_display()}). Ingano: "
        )
        product.whatsapp_url = f"https://wa.me/{settings.MARKET_WHATSAPP}?text={quote(message)}"

    context = {
        "products": products,
        "categories": Category.objects.all(),
        "chosen": chosen,
    }
    return render(request, "market/product_list.html", context)


def register(request):
    """A farmer creates an account. This makes one User AND one Seller, linked one-to-one."""
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            # 1. The login account.
            user = User.objects.create_user(username=data["username"], password=data["password1"])
            # 2. The seller, linked to that account (the one-to-one link).
            Seller.objects.create(user=user, name=data["name"], phone=data["phone"], village=data["village"])
            # 3. Log them in straight away.
            login(request, user)
            messages.success(request, "Murakaza neza! Konti yawe yafunguwe.")
            return redirect("market:my_products")
    else:
        form = RegisterForm()
    return render(request, "market/register.html", {"form": form})


# ---------------------------------------------------------------
# Pages only a logged-in seller can see
# @login_required sends anyone not logged in to the login page first.
# ---------------------------------------------------------------

def get_seller(user):
    """The Seller for this login, or None (e.g. the admin account has no seller)."""
    # hasattr is False when the one-to-one link is empty.
    if hasattr(user, "seller"):
        return user.seller
    return None


@login_required
def my_products(request):
    """The seller's own crops: 'Ibicuruzwa byanjye'."""
    seller = get_seller(request.user)
    if seller is None:
        messages.error(request, "Iyi konti ntabwo ari iy'umuhinzi.")
        return redirect("market:products")

    # ONE-TO-MANY backwards: seller.products comes from related_name="products".
    products = seller.products.all()
    return render(request, "market/my_products.html", {"seller": seller, "products": products})


@login_required
def my_sales(request):
    """The seller's sales and money: 'Ibyo nagurishije'."""
    seller = get_seller(request.user)
    if seller is None:
        messages.error(request, "Iyi konti ntabwo ari iy'umuhinzi.")
        return redirect("market:products")

    # Follow the links backwards: order -> product -> seller.
    # select_related fetches each order's product in the same database trip.
    orders = Order.objects.filter(product__seller=seller).select_related("product")

    # Add up the farmer's money (seller_payout = total minus your commission).
    paid_to_me = 0  # you already sent it to them
    waiting = 0     # the buyer paid, but you have not sent it to them yet
    for order in orders:
        if order.status == Order.Status.SELLER_PAID:
            paid_to_me += order.seller_payout
        elif order.status in (Order.Status.PAID, Order.Status.DELIVERED):
            waiting += order.seller_payout

    context = {"seller": seller, "orders": orders, "paid_to_me": paid_to_me, "waiting": waiting}
    return render(request, "market/my_sales.html", context)


@login_required
def add_product(request):
    """The seller adds a new crop to sell."""
    seller = get_seller(request.user)
    if seller is None:
        return redirect("market:products")

    if request.method == "POST":
        # request.FILES carries the photo.
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save(commit=False)  # build it, but don't save yet...
            product.seller = seller             # ...because we must set the seller first
            product.save()                      # now it has an id
            form.save_m2m()                     # many-to-many needs the id, so it is saved last
            messages.success(request, f"{product.name} yongeweho.")
            return redirect("market:my_products")
    else:
        form = ProductForm()
    return render(request, "market/product_form.html", {"form": form, "title": "Ongeraho igicuruzwa"})


@login_required
def edit_product(request, pk):
    """The seller changes one of their crops (price, quantity, ...)."""
    # seller=... makes sure nobody can edit another farmer's crop by changing the number in the address.
    product = get_object_or_404(Product, pk=pk, seller__user=request.user)

    if request.method == "POST":
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            form.save()  # with an instance, save() also saves the categories
            messages.success(request, f"{product.name} yahinduwe.")
            return redirect("market:my_products")
    else:
        form = ProductForm(instance=product)  # instance= fills the boxes with the current values
    return render(request, "market/product_form.html", {"form": form, "title": f"Hindura {product.name}"})


@login_required
def delete_product(request, pk):
    """Ask 'are you sure?' first (GET), then delete (POST)."""
    product = get_object_or_404(Product, pk=pk, seller__user=request.user)

    if request.method == "POST":
        if product.orders.exists():
            # Order.product uses PROTECT, so a crop that was ordered can't be deleted.
            product.is_available = False
            product.save()
            messages.info(request, f"{product.name} cyaguzwe mbere, ntigishobora gusibwa. Twagihishe ku isoko.")
        else:
            product.delete()
            messages.success(request, f"{product.name} cyasibwe.")
        return redirect("market:my_products")

    return render(request, "market/product_confirm_delete.html", {"product": product})
