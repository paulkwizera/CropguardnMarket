from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import path
from django.utils.html import format_html

from .models import Category, Order, Product, Seller, TaxPayment
from .taxes import monthly_taxes


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name",)


class ProductInline(admin.TabularInline):
    model = Product
    extra = 1
    fields = ("name", "unit", "price", "quantity", "is_available")


class SellerAdminForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        # The seller must be told why.
        needs_reason = data.get("status") in (Seller.Status.REJECTED, Seller.Status.SUSPENDED)
        if needs_reason and not (data.get("review_note") or "").strip():
            self.add_error("review_note", "Write the reason. The seller will see it.")
        return data


@admin.register(Seller)
class SellerAdmin(admin.ModelAdmin):
    """Where you approve, reject and suspend sellers."""

    form = SellerAdminForm
    list_display = ("name", "status", "phone", "village", "user", "created_at")
    list_filter = ("status",)  # click "Pending" to see who is waiting
    search_fields = ("name", "phone")
    actions = ["approve"]
    readonly_fields = ("photo_preview", "rules_accepted_at", "created_at")
    fieldsets = [
        ("Decision", {"fields": ["status", "review_note"]}),
        ("Request", {"fields": ["user", "name", "phone", "village", "about", "proof_photo", "photo_preview", "created_at"]}),
        ("Seller", {"fields": ["whatsapp", "rules_accepted_at", "notes"]}),
    ]
    inlines = [ProductInline]

    @admin.display(description="Photo")
    def photo_preview(self, seller):
        if not seller.proof_photo:
            return "No photo sent"
        return format_html('<img src="{}" style="max-width: 400px">', seller.proof_photo.url)

    @admin.action(description="Approve selected sellers")
    def approve(self, request, sellers):
        count = sellers.update(status=Seller.Status.APPROVED, review_note="")
        self.message_user(request, f"{count} seller(s) approved.")

    def get_urls(self):
        # Our own admin page. It must come first, or Django reads "tax" as a seller's id.
        return [path("tax/", self.admin_site.admin_view(self.tax_view), name="market_tax")] + super().get_urls()

    def tax_view(self, request):
        """Every seller's market tax, month by month, with a button to record a payment."""
        if not self.has_change_permission(request):
            raise PermissionDenied
        rows = monthly_taxes()

        if request.method == "POST":
            for row in rows:
                chosen = f"{row.seller.pk}/{row.month:%Y-%m}" == request.POST.get("paid")
                # owed is 0 after the first click, so clicking twice records it once.
                if chosen and row.finished and row.owed:
                    TaxPayment.objects.create(seller=row.seller, month=row.month, amount=row.owed)
                    self.message_user(request, f"{row.seller} paid {row.owed} RWF for {row.month:%m/%Y}.")
            return redirect("admin:market_tax")

        # Late first, then other unpaid months, then the rest. Each group stays newest first.
        rows.sort(key=lambda row: (not row.late, not (row.finished and row.owed)))
        context = {
            **self.admin_site.each_context(request),
            "title": "Market tax",
            "rows": rows,
            "owed": sum(row.owed for row in rows if row.finished),
            "paid": sum(row.paid for row in rows),
        }
        return render(request, "admin/market/tax.html", context)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "seller", "price", "unit", "quantity", "is_available")
    list_filter = ("is_available", "unit", "seller", "categories")
    filter_horizontal = ("categories",)  # a two-box picker for many-to-many
    list_editable = ("price", "quantity", "is_available")
    search_fields = ("name", "seller__name")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "created_at", "buyer_name", "buyer_phone", "product", "quantity",
        "total", "delivery_cost", "tax", "status", "warning",
    )
    list_filter = ("status", "product__seller")
    list_editable = ("status",)
    search_fields = ("buyer_name", "buyer_phone", "product__name")
    readonly_fields = ("total", "tax", "seller_confirmed_at", "buyer_confirmed_at", "sold_at")

    @admin.display(description="Total (RWF)")
    def total(self, order):
        return order.total if order.pk else "-"

    @admin.display(description="Market tax (RWF)")
    def tax(self, order):
        return order.tax if order.pk else "-"

    @admin.display(description="Check")
    def warning(self, order):
        return "⚠ Buyer received it, seller did not report it" if order.needs_check else ""


@admin.register(TaxPayment)
class TaxPaymentAdmin(admin.ModelAdmin):
    """Payments recorded on the Market tax page. Fix or delete a mistake here."""

    list_display = ("seller", "month", "amount", "created_at")
    list_filter = ("seller",)
