"""Shows the tables on Django's built-in admin site (/django-admin/), for looking
inside the database. (This is Django's developer tool, not the restaurant's admin panel.)"""

from django.contrib import admin

from .models import CartItem, Customer, Employee, MenuItem, Order, OrderItem, RestaurantAdmin


@admin.register(RestaurantAdmin)
class RestaurantAdminAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "phone")
    search_fields = ("name", "user__email")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "phone", "address")
    search_fields = ("name", "user__email")


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("name", "designation", "salary", "email", "phone")
    search_fields = ("name", "email", "designation")


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ("name", "price", "quantity", "is_listed")
    list_filter = ("is_listed",)
    search_fields = ("name",)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("number", "customer", "total", "paid_at")
    inlines = [OrderItemInline]


admin.site.register(CartItem)
