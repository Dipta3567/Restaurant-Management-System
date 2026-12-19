"""Which web address opens which view (Python: the menu numbers in main.py)."""

from django.urls import path

from . import views

app_name = "restaurant"   # so templates can write {% url 'restaurant:home' %}

urlpatterns = [
    path("", views.home, name="home"),
    path("sign-out/", views.sign_out, name="sign_out"),
    path("admin-panel/", views.admin_entry, name="admin"),
    path("admin-panel/first-admin/", views.first_admin, name="first_admin"),
    path("admin-panel/dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("admin-panel/menu/<int:pk>/edit/", views.item_edit, name="item_edit"),
    path("admin-panel/menu/<int:pk>/delete/", views.item_delete, name="item_delete"),
    path("admin-panel/employees/<int:pk>/edit/", views.employee_edit, name="employee_edit"),
    path("admin-panel/employees/<int:pk>/remove/", views.employee_remove, name="employee_remove"),
    path("customer/", views.customer_entry, name="customer"),
    path("customer/dashboard/", views.customer_dashboard, name="customer_dashboard"),
    path("customer/cart/add/<int:pk>/", views.cart_add, name="cart_add"),
    path("customer/cart/remove/<int:pk>/", views.cart_remove, name="cart_remove"),
    path("customer/pay/", views.customer_pay, name="customer_pay"),
]
