"""Our own guard for seller pages. Use it like @login_required."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .models import Seller


def get_seller(user):
    """The Seller for this login, or None (e.g. a buyer, or the admin account)."""
    # hasattr is False when the one-to-one link is empty.
    if hasattr(user, "seller"):
        return user.seller
    return None


def approved_seller_required(view):
    """Only sellers the admin approved, who also accepted the rules, can open the page.

    1. Not logged in      -> the login page (login_required does this)
    2. Never asked        -> the "ask to sell" page
    3. Not approved       -> the page that says where their request is
    4. Rules not accepted -> the rules page
    """

    @login_required
    @wraps(view)
    def guard(request, *args, **kwargs):
        seller = get_seller(request.user)
        if seller is None:
            return redirect("market:apply")
        if seller.status != Seller.Status.APPROVED:
            return redirect("market:seller_status")
        if seller.rules_accepted_at is None:
            return redirect("market:rules")
        return view(request, *args, **kwargs)

    return guard
