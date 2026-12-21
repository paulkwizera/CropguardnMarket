from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .decorators import approved_seller_required, get_seller
from .forms import DeliveryCostForm, OrderForm, ProductForm, RegisterForm, SellerApplicationForm, SellerRulesForm
from .models import Category, Order, Product, Seller
from .taxes import monthly_taxes


def whatsapp_url(number, message):
    """A link that opens WhatsApp with the message already typed."""
    return f"https://wa.me/{number}?text={quote(message)}"


# ---------------------------------------------------------------
# Pages anyone can see
# ---------------------------------------------------------------

def product_list(request):
    """Everything for sale right now. Only approved sellers' products."""
    products = Product.on_market()

    # MANY-TO-MANY in a query: ?category=3 in the address shows only that category.
    chosen = request.GET.get("category")
    if chosen:
        products = products.filter(categories__id=chosen)

    for product in products:
        message = (
            f"Muraho, ndabaza kuri {product.name} "
            f"({product.price} RWF kuri {product.get_unit_display()}) nabonye kuri CropGuard n Market."
        )
        product.whatsapp_url = whatsapp_url(product.seller.contact_number, message)

    context = {
        "products": products,
        "categories": Category.objects.all(),
        "chosen": chosen,
    }
    return render(request, "market/product_list.html", context)


def buy(request, pk):
    """Order one product. Works with or without an account."""
    # on_market() makes sure nobody can order from a suspended seller by typing the address.
    product = get_object_or_404(Product.on_market(), pk=pk)
    buyer = request.user if request.user.is_authenticated else None

    if request.method == "POST":
        form = OrderForm(request.POST, product=product)
        if form.is_valid():
            order = form.save(commit=False)
            order.product = product
            order.buyer = buyer  # None for a guest
            order.save()
            # Remember it in this browser, so only this buyer can open the "thank you" page.
            request.session["last_order"] = order.pk
            return redirect("market:order_done")
    else:
        initial = {"quantity": 1, "wants_delivery": "no"}
        if buyer:
            # Fill in what we already know, from their last order.
            last = buyer.orders.first()
            initial["buyer_name"] = last.buyer_name if last else buyer.first_name
            initial["buyer_phone"] = last.buyer_phone if last else ""
        form = OrderForm(initial=initial, product=product)
    return render(request, "market/buy.html", {"form": form, "product": product})


def order_done(request):
    """The order is saved. Now the buyer messages the seller on WhatsApp."""
    order = get_object_or_404(
        Order.objects.select_related("product__seller"), pk=request.session.get("last_order")
    )
    if order.wants_delivery:
        delivery = f"Ndashaka ko mubizana: {order.delivery_place}. Kubizana byatwara angahe?"
    else:
        delivery = "Nzaza kubifata."
    message = (
        f"Muraho, natumije {order.quantity} {order.product.get_unit_display()} {order.product.name} "
        f"kuri CropGuard n Market. Igiciro cyose: {order.total} RWF. "
        f"Nitwa {order.buyer_name}. {delivery}"
    )
    url = whatsapp_url(order.product.seller.contact_number, message)
    return render(request, "market/order_done.html", {"order": order, "whatsapp_url": url})


def register(request):
    """Anyone creates an account. It can buy; to sell, they must ask (see apply)."""
    # Where to go afterwards, e.g. the "ask to sell" page. Only addresses on our own site are allowed.
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = ""

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            user = User.objects.create_user(
                username=data["username"], password=data["password1"], first_name=data["name"]
            )
            login(request, user)  # log them in straight away
            messages.success(request, "Murakaza neza! Konti yawe yafunguwe.")
            return redirect(next_url or "market:products")
    else:
        form = RegisterForm()
    return render(request, "market/register.html", {"form": form, "next": next_url})


# ---------------------------------------------------------------
# Pages for anyone logged in
# @login_required sends anyone not logged in to the login page first.
# ---------------------------------------------------------------

@login_required
def after_login(request):
    """Sellers go to their products, buyers go to the market."""
    if get_seller(request.user):
        return redirect("market:my_products")
    return redirect("market:products")


@login_required
def my_orders(request):
    """What this person bought while logged in: 'Ibyo naguze'."""
    orders = request.user.orders.select_related("product__seller")
    return render(request, "market/my_orders.html", {"orders": orders})


@login_required
@require_POST
@transaction.atomic
def confirm_received(request, pk):
    """The buyer says: I received it. This counts as a sale even if the seller stays silent."""
    # buyer=request.user: nobody can confirm someone else's order.
    order = get_object_or_404(Order, pk=pk, buyer=request.user)
    if order.buyer_confirmed_at is None:
        order.confirm_by_buyer()
        messages.success(request, "Murakoze kubyemeza!")
    return redirect("market:my_orders")


@login_required
def apply(request):
    """Ask to become a seller. The admin decides in /admin/."""
    seller = get_seller(request.user)
    # Someone already approved or suspended can't use this page to change their status.
    if seller and seller.status in (Seller.Status.APPROVED, Seller.Status.SUSPENDED):
        return redirect("market:seller_status")

    if request.method == "POST":
        form = SellerApplicationForm(request.POST, request.FILES, instance=seller)
        if form.is_valid():
            seller = form.save(commit=False)
            seller.user = request.user
            seller.status = Seller.Status.PENDING  # a rejected person goes back in the queue
            seller.review_note = ""
            seller.save()
            messages.success(request, "Ubusabe bwawe bwoherejwe.")
            return redirect("market:seller_status")
    else:
        form = SellerApplicationForm(instance=seller, initial=None if seller else {"name": request.user.first_name})
    return render(request, "market/apply.html", {"form": form})


@login_required
def seller_status(request):
    """Where the request is: waiting, rejected or suspended, and how to reach the admin."""
    seller = get_seller(request.user)
    if seller is None:
        return redirect("market:apply")
    if seller.status == Seller.Status.APPROVED:
        return redirect("market:my_products")
    message = f"Muraho, nitwa {seller.name}. Konti yanjye ni {request.user.username}. Ndashaka kuvugana ku bijyanye no kugurisha ku isoko."
    context = {
        "seller": seller,
        "admin_phone": "0" + settings.MARKET_WHATSAPP[3:],
        "whatsapp_url": whatsapp_url(settings.MARKET_WHATSAPP, message),
    }
    return render(request, "market/seller_status.html", context)


@login_required
def rules(request):
    """An approved seller accepts the rules and gives their WhatsApp number."""
    seller = get_seller(request.user)
    if seller is None or seller.status != Seller.Status.APPROVED:
        return redirect("market:seller_status")

    if request.method == "POST":
        form = SellerRulesForm(request.POST)
        if form.is_valid():
            seller.whatsapp = form.cleaned_data["whatsapp"]
            seller.rules_accepted_at = seller.rules_accepted_at or timezone.now()
            # update_fields: save only these two, never the status.
            seller.save(update_fields=["whatsapp", "rules_accepted_at"])
            messages.success(request, "Urakoze! Ubu ushobora kugurisha.")
            return redirect("market:my_products")
    else:
        form = SellerRulesForm(initial={"whatsapp": seller.whatsapp or seller.phone})
    return render(request, "market/rules.html", {"form": form, "seller": seller})


# ---------------------------------------------------------------
# Pages only an APPROVED seller can see
# @approved_seller_required is our own guard: see decorators.py.
# ---------------------------------------------------------------

@approved_seller_required
def my_products(request):
    """The seller's own crops: 'Ibicuruzwa byanjye'."""
    seller = request.user.seller

    # ONE-TO-MANY backwards: seller.products comes from related_name="products".
    products = seller.products.all()
    return render(request, "market/my_products.html", {"seller": seller, "products": products})


# A suspended seller can still open this one: it is their own record of past sales.
@login_required
def my_sales(request):
    """The seller's orders, sales and market tax: 'Ibyo nagurishije'."""
    seller = get_seller(request.user)
    if seller is None:
        return redirect("market:apply")

    # Follow the links backwards: order -> product -> seller.
    # select_related fetches each order's product in the same database trip.
    orders = Order.objects.filter(product__seller=seller).select_related("product")
    months = monthly_taxes(seller)  # see taxes.py

    context = {
        "seller": seller,
        "orders": orders,
        "months": months,
        "owed_now": sum(row.owed for row in months if row.finished),
        "this_month": next((row for row in months if not row.finished), None),
        "is_late": any(row.late for row in months),
        "admin_phone": "0" + settings.MARKET_WHATSAPP[3:],
    }
    return render(request, "market/my_sales.html", context)


@login_required
@require_POST
@transaction.atomic
def update_order(request, pk):
    """The seller's buttons on an order: save the delivery cost, sold, or cancel."""
    order = get_object_or_404(Order, pk=pk, product__seller__user=request.user)
    action = request.POST.get("action")

    # Once the seller confirmed, or the order is cancelled, only the admin can change it.
    if order.seller_confirmed_at or order.status == Order.Status.CANCELLED:
        messages.error(request, "Iyi komande ntigihinduka. Vugana n'ubuyobozi bw'isoko.")
        return redirect("market:my_sales")

    if action == "cancel":
        if order.status == Order.Status.SOLD:  # the buyer already said they received it
            messages.error(request, "Umuguzi yemeje ko yabibonye, ntushobora kubihagarika.")
        else:
            order.status = Order.Status.CANCELLED
            order.save()
            messages.info(request, "Komande yahagaritswe.")
    elif action in ("save", "sold"):
        if order.wants_delivery:
            form = DeliveryCostForm(request.POST, instance=order)
            if not form.is_valid():
                messages.error(request, "Andika igiciro cyo kubizana mu mibare gusa.")
                return redirect("market:my_sales")
            order = form.save()
        if action == "sold":
            order.confirm_by_seller()
        messages.success(request, "Byabitswe.")
    return redirect("market:my_sales")


@approved_seller_required
def add_product(request):
    """The seller adds a new crop to sell."""
    seller = request.user.seller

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


@approved_seller_required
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


@approved_seller_required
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
