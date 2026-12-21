"""Works out the monthly market tax from the orders that were sold.

Nothing here is saved: the numbers are added up again each time,
so they are always right, even after an order is cancelled.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone

from .models import Order, Seller, TaxPayment

TAX_DUE_DAY = 5  # the tax for January must be paid by 5 February


def next_month(month):
    """1 January -> 1 February. 32 days after the 1st is always in the next month."""
    return (month + timedelta(days=32)).replace(day=1)


@dataclass
class MonthTax:
    """One seller, one month."""

    seller: Seller
    month: date  # always the 1st
    sales: int = 0
    tax: int = 0
    paid: int = 0
    to_check: int = 0  # sales the buyer confirmed but the seller did not

    @property
    def owed(self):
        return max(0, self.tax - self.paid)

    @property
    def finished(self):
        """The month is over, so no more sales can be added to it."""
        return timezone.localdate() >= next_month(self.month)

    @property
    def due_date(self):
        return next_month(self.month).replace(day=TAX_DUE_DAY)

    @property
    def late(self):
        return self.owed > 0 and timezone.localdate() > self.due_date


def monthly_taxes(seller=None):
    """A MonthTax for every month with sales or payments, newest first. One seller, or all of them."""
    orders = Order.objects.filter(status=Order.Status.SOLD).select_related("product__seller")
    payments = TaxPayment.objects.select_related("seller")
    if seller:
        orders = orders.filter(product__seller=seller)
        payments = payments.filter(seller=seller)

    months = {}

    def get(seller, month):
        return months.setdefault((seller.pk, month), MonthTax(seller, month))

    for order in orders:
        row = get(order.product.seller, timezone.localdate(order.sold_at).replace(day=1))
        row.sales += order.total
        row.tax += order.tax
        row.to_check += order.needs_check
    for payment in payments:
        get(payment.seller, payment.month).paid += payment.amount

    return sorted(months.values(), key=lambda row: row.month, reverse=True)
