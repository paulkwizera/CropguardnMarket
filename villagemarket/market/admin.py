from django.contrib import admin

from .models import Category, Order, Product, Seller


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name",)


class ProductInline(admin.TabularInline):
    model = Product
    extra = 1
    fields = ("name", "unit", "price", "quantity", "is_available")


@admin.register(Seller)
class SellerAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "village", "user")
    search_fields = ("name", "phone")
    inlines = [ProductInline]


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "seller", "price", "unit", "quantity", "is_available")
    list_filter = ("is_available", "unit", "seller", "categories")
    filter_horizontal = ("categories",)  # a two-box picker for many-to-many
    list_editable = ("price", "quantity", "is_available")
    search_fields = ("name", "seller__name")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("created_at", "buyer_name", "product", "quantity", "total", "commission", "seller_payout", "status")
    list_filter = ("status",)
    list_editable = ("status",)
    search_fields = ("buyer_name", "buyer_phone", "product__name")
    readonly_fields = ("total", "commission", "seller_payout")

    @admin.display(description="Total (RWF)")
    def total(self, order):
        return order.total

    @admin.display(description="Your commission (RWF)")
    def commission(self, order):
        return order.commission

    @admin.display(description="Pay seller (RWF)")
    def seller_payout(self, order):
        return order.seller_payout

    def changelist_view(self, request, extra_context=None):
        # Show what you've earned from completed sales above the order list.
        done = Order.objects.filter(status=Order.Status.SELLER_PAID)
        earned = sum(order.commission for order in done.select_related("product"))
        extra_context = {**(extra_context or {}), "title": f"Orders · earned so far: {earned:,} RWF"}
        return super().changelist_view(request, extra_context)
