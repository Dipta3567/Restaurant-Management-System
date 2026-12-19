"""
Views: one Python function per page. Each gets the browser's request and
returns a page (render) or sends the browser somewhere else (redirect).

They replace the menus in main.py:

    main menu (1 Admin Login, 2 Customer Login, 3 Exit)   -> home, admin_entry, first_admin,
                                                             customer_entry, sign_out
    Admin_interface() menu                                -> admin_dashboard, item_edit, item_delete,
                                                             employee_edit, employee_remove
    customer_interface() menu                             -> customer_dashboard, cart_add, cart_remove,
                                                             customer_pay

The rules are NOT here; they're in models.py, so every page uses the same ones.
"""

from datetime import datetime, time, timedelta
from functools import wraps
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import login, logout
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services
from .forms import (EMAIL_TAKEN, AddByNameForm, AddToCartForm, EmployeeForm, MenuItemEditForm, MenuItemForm,
                    PayForm, PersonForm, SignInForm)
from .models import MAX_PRICE, MAX_STOCK, Employee, MenuItem, Order, RestaurantAdmin, clean_name, tk

DEMO = {
    "admin_emails": ["admin@example.com"],
    "customer_emails": ["customer1@example.com", "customer2@example.com"],
    "password": "demo1234",
}


# ----- Who may open which page --------------------------------------------------

def _role_required(role, entry, who):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            person = services.profile(request.user, role)
            if person is None:
                messages.info(request, f"Please sign in as {who} first.")
                return redirect(entry)
            return view(request, person, *args, **kwargs)
        return wrapper
    return decorator


admin_required = _role_required("admin", "restaurant:admin", "an admin")
customer_required = _role_required("customer", "restaurant:customer", "a customer")


def _url(name, **params):
    """Address of a page with ?tab=... (and anything else) on the end."""
    params = {k: v for k, v in params.items() if v}
    return reverse(name) + ("?" + urlencode(params) if params else "")


def _open_account(form, opener):
    """Open an account from a valid PersonForm with services.open_admin or
    open_customer. Returns the new person, or None with the error on the form
    (the email was taken a moment ago, e.g. by a double click on the button)."""
    d = form.cleaned_data
    try:
        return opener(d["name"], d["email"], d["phone"], d["address"], d["password1"])
    except services.EmailTaken:
        form.add_error("email", EMAIL_TAKEN)
        return None


def _show(request, result, url):
    """Show a Result as a message and go back to the page (Post/Redirect/Get:
    pressing refresh afterwards won't do it twice)."""
    (messages.success if result.ok else messages.error)(request, result.message)
    return redirect(url)


# ----- Home: the old main menu ------------------------------------------------------

def home(request):
    for role, page in (("admin", "restaurant:admin_dashboard"), ("customer", "restaurant:customer_dashboard")):
        if services.profile(request.user, role):
            return redirect(page)
    return render(request, "restaurant/home.html", {
        "demo": DEMO,
        "demo_ready": RestaurantAdmin.objects.filter(user__username__in=DEMO["admin_emails"]).exists(),
        "needs_first_admin": not RestaurantAdmin.objects.exists(),
        "ready_count": MenuItem.objects.ready().count(),
    })


def _sign_in(request, role, form):
    """Check a SignInForm and sign in. Returns a redirect, or None (errors are on the form)."""
    if form.is_valid():
        person, error = services.sign_in(role, form.cleaned_data["email"], form.cleaned_data["password"])
        if person:
            login(request, person.user)
            messages.success(request, f"Welcome {person.name}")   # Python: print(f"Welcome {name}")
            return redirect("restaurant:admin_dashboard" if role == "admin" else "restaurant:customer_dashboard")
        form.add_error(None, error)
    return None


def admin_entry(request):
    """Main menu 1: Admin Login. Python only asked for a name, email, phone and
    address, so anyone could get in. There is no sign-up here: admins add admins."""
    form = SignInForm(request.POST or None)
    if request.method == "POST":
        done = _sign_in(request, "admin", form)
        if done:
            return done
    return render(request, "restaurant/sign_in.html", {
        "role": "admin", "tab": "signin", "signin_form": form,
        "needs_first_admin": not RestaurantAdmin.objects.exists(),
    })


def first_admin(request):
    """New: makes the very first admin account. Closes once one exists."""
    if RestaurantAdmin.objects.exists():
        messages.info(request, "The restaurant already has an admin. Sign in, or ask an admin to add you.")
        return redirect("restaurant:admin")
    form = PersonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        admin = _open_account(form, services.open_admin)
        if admin:
            login(request, admin.user)
            messages.success(request, f"Admin account created. Welcome, {admin.name}.")
            return redirect("restaurant:admin_dashboard")
    return render(request, "restaurant/first_admin.html", {"form": form})


def customer_entry(request):
    """Main menu 2: Customer Login, with a sign-in tab and a create-an-account tab.
    Python asked for the details every time and forgot the cart at Exit."""
    tab = request.GET.get("tab", "signin")
    signin_form, signup_form = SignInForm(), PersonForm()

    if request.method == "POST":
        if request.POST.get("action") == "signup":
            tab = "signup"
            signup_form = PersonForm(request.POST)
            customer = _open_account(signup_form, services.open_customer) if signup_form.is_valid() else None
            if customer:
                login(request, customer.user)
                messages.success(request, f"Account created. Welcome {customer.name}")
                return redirect("restaurant:customer_dashboard")
        else:
            tab = "signin"
            signin_form = SignInForm(request.POST)
            done = _sign_in(request, "customer", signin_form)
            if done:
                return done

    if tab not in ("signin", "signup"):
        tab = "signin"
    return render(request, "restaurant/sign_in.html", {
        "role": "customer", "tab": tab, "signin_form": signin_form, "signup_form": signup_form,
    })


@require_POST
def sign_out(request):
    """Admin 6. Log Out, customer 5. Exit, and main menu 3. Exit."""
    person = services.profile(request.user, "admin") or services.profile(request.user, "customer")
    logout(request)
    messages.info(request, f"Signed out. Bye {person.name}!" if person else "Signed out.")
    return redirect("restaurant:home")


# ----- Admin: the old Admin_interface() menu ---------------------------------------------

ADMIN_TABS = [("menu", "Menu"), ("add_item", "Add an item"), ("employees", "Employees"),
              ("add_employee", "Add an employee"), ("orders", "Orders"), ("admins", "Admins")]


@admin_required
def admin_dashboard(request, me):
    tab = request.GET.get("tab", "menu")
    if tab not in dict(ADMIN_TABS):
        tab = "menu"
    item_form, employee_form, admin_form = MenuItemForm(), EmployeeForm(), PersonForm()

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add_item":                       # menu 1: Add New Item
            tab = "add_item"
            item_form = MenuItemForm(request.POST)
            if item_form.is_valid():
                d = item_form.cleaned_data
                result = me.add_new_item(d["name"], d["price"], d["quantity"])
                if result.ok:
                    return _show(request, result, _url("restaurant:admin_dashboard"))
                item_form.add_error(None, result.message)
        elif action == "add_employee":                 # menu 2: Add New Employee
            tab = "add_employee"
            employee_form = EmployeeForm(request.POST)
            if employee_form.is_valid():
                result = me.add_employee(**employee_form.cleaned_data)
                if result.ok:
                    return _show(request, result, _url("restaurant:admin_dashboard", tab="employees"))
                employee_form.add_error(None, result.message)
        elif action == "add_admin":                    # new: another admin account
            tab = "admins"
            admin_form = PersonForm(request.POST)
            new = _open_account(admin_form, services.open_admin) if admin_form.is_valid() else None
            if new:
                messages.success(request, f"{new.name} can now sign in as an admin.")
                return redirect(_url("restaurant:admin_dashboard", tab="admins"))

    items = list(MenuItem.objects.on_menu())             # menu 4: View Items
    employees = list(me.view_employee())                 # menu 3: View Employee
    sales = Order.objects.aggregate(total=Sum("total"), count=Count("id"))
    # From midnight today (in TIME_ZONE). A range, not paid_at__date: on MySQL, __date
    # with time zones needs MySQL's time zone tables, which a fresh Windows install lacks.
    midnight = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    today_sales = Order.objects.filter(paid_at__gte=midnight, paid_at__lt=midnight + timedelta(days=1)) \
        .aggregate(total=Sum("total"), count=Count("id"))
    return render(request, "restaurant/admin_panel.html", {
        "me": me, "tabs": ADMIN_TABS, "tab": tab,
        "item_form": item_form, "employee_form": employee_form, "admin_form": admin_form,
        "items": items, "ready": sum(1 for i in items if i.quantity > 0),
        "sold_out": sum(1 for i in items if i.quantity == 0),
        "employees": employees, "salary_bill": sum(e.salary for e in employees),
        "sales_total": sales["total"] or 0, "sales_count": sales["count"],
        "today_total": today_sales["total"] or 0, "today_count": today_sales["count"],
        "orders": Order.objects.select_related("customer").prefetch_related("items").order_by("-id")[:200]
        if tab == "orders" else None,
        "admins": RestaurantAdmin.objects.select_related("user").order_by("id") if tab == "admins" else None,
        "max_price": tk(MAX_PRICE), "max_stock": f"{MAX_STOCK:,}",
    })


def _menu_item(pk):
    return get_object_or_404(MenuItem, pk=pk, is_listed=True)


@admin_required
def item_edit(request, me, pk):
    """New: change an item's price or how many plates are ready."""
    item = _menu_item(pk)
    form = MenuItemEditForm(request.POST or None, initial={"price": item.price, "quantity": item.quantity})
    if request.method == "POST" and form.is_valid():
        result = me.update_item(item, form.cleaned_data["price"], form.cleaned_data["quantity"])
        if result.ok:
            return _show(request, result, _url("restaurant:admin_dashboard"))
        form.add_error(None, result.message)
    return render(request, "restaurant/item_edit.html", {"item": item, "form": form,
                                                         "in_carts": item.in_carts.count()})


@admin_required
def item_delete(request, me, pk):
    """Menu 5: Delete Item. A confirm page first (Python deleted at once)."""
    item = _menu_item(pk)
    back = _url("restaurant:admin_dashboard")
    if request.method == "POST":
        return _show(request, me.remove_item(item), back)
    in_carts = item.in_carts.count()
    return render(request, "restaurant/confirm.html", {
        "title": f"Delete {item.name}?", "back": back, "button": "Delete it", "danger": True,
        "intro": "It leaves the menu at once. Paid bills keep their copy of it."
                 + (f" It is in {in_carts} customer cart{'s' if in_carts != 1 else ''} now; it will be taken out."
                    if in_carts else ""),
        "rows": [("Item", item.name), ("Price", tk(item.price)), ("Plates ready", item.quantity)],
    })


@admin_required
def employee_edit(request, me, pk):
    """New: change an employee's details."""
    employee = get_object_or_404(Employee, pk=pk)
    back = _url("restaurant:admin_dashboard", tab="employees")
    initial = {f: getattr(employee, f) for f in ("name", "designation", "phone", "email", "address", "age", "salary")}
    form = EmployeeForm(request.POST or None, initial=initial, employee=employee)
    if request.method == "POST" and form.is_valid():
        result = me.update_employee(employee, **form.cleaned_data)
        if result.ok:
            return _show(request, result, back)
        form.add_error(None, result.message)
    return render(request, "restaurant/employee_edit.html", {"employee": employee, "form": form, "back": back})


@admin_required
def employee_remove(request, me, pk):
    """New: remove an employee, with a confirm page."""
    employee = get_object_or_404(Employee, pk=pk)
    back = _url("restaurant:admin_dashboard", tab="employees")
    if request.method == "POST":
        return _show(request, me.remove_employee(employee), back)
    return render(request, "restaurant/confirm.html", {
        "title": f"Remove {employee.name}?", "back": back, "button": "Remove", "danger": True,
        "intro": "They leave the employee list for good.",
        "rows": [("Name", employee.name), ("Designation", employee.designation), ("Salary", tk(employee.salary))],
    })


# ----- Customer: the old customer_interface() menu -----------------------------------------

CUSTOMER_TABS = [("menu", "Menu"), ("cart", "Cart"), ("orders", "My orders")]


@customer_required
def customer_dashboard(request, customer):
    tab = request.GET.get("tab", "menu")
    if tab not in dict(CUSTOMER_TABS):
        tab = "menu"
    q = clean_name(request.GET.get("q", ""))[:60]
    by_name = AddByNameForm()

    if request.method == "POST" and request.POST.get("action") == "by_name":   # menu 2 as in Python
        tab = "menu"
        by_name = AddByNameForm(request.POST)
        if by_name.is_valid():
            d = by_name.cleaned_data
            result = customer.add_to_cart_by_name(d["name"], d["quantity"])
            if result.ok:
                return _show(request, result, _url("restaurant:customer_dashboard"))
            by_name.add_error(None, result.message)

    items = MenuItem.objects.on_menu()         # menu 1: View Menu (sold-out items are marked)
    if q:
        items = items.filter(name__icontains=q)
    cart = list(customer.cart())               # menu 3: View Cart
    return render(request, "restaurant/customer.html", {
        "customer": customer, "tabs": CUSTOMER_TABS, "tab": tab, "q": q, "by_name": by_name,
        "items": list(items[:300]) if tab == "menu" else None,
        "menu_empty": not MenuItem.objects.on_menu().exists(),
        "cart": cart, "cart_total": sum(r.line_total for r in cart),
        "cart_count": sum(r.quantity for r in cart),
        "orders": customer.orders()[:100] if tab == "orders" else None,
    })


@customer_required
@require_POST
def cart_add(request, customer, pk):
    """The Add button next to an item (menu 2)."""
    item = get_object_or_404(MenuItem, pk=pk)
    back = _url("restaurant:customer_dashboard", q=clean_name(request.POST.get("q", ""))[:60])
    form = AddToCartForm(request.POST)
    if not form.is_valid():
        messages.error(request, f"{item.name}: {form.errors['quantity'][0]}")
        return redirect(back)
    return _show(request, customer.add_to_cart(item, form.cleaned_data["quantity"]), back)


@customer_required
@require_POST
def cart_remove(request, customer, pk):
    """New: take something out of the cart."""
    item = get_object_or_404(MenuItem, pk=pk)
    return _show(request, customer.remove_from_cart(item), _url("restaurant:customer_dashboard", tab="cart"))


@customer_required
def customer_pay(request, customer):
    """Menu 4: PayBill. A confirm page shows the bill first."""
    back = _url("restaurant:customer_dashboard", tab="cart")
    cart = list(customer.cart())
    if not cart:
        messages.info(request, "Your cart is empty.")   # Python "paid" 0 Tk here
        return redirect(back)
    total = sum(r.line_total for r in cart)
    form = PayForm(request.POST or None, initial={"expected_total": total})
    if request.method == "POST":
        if not form.is_valid():
            messages.error(request, "Something went wrong. Please check your cart and try again.")
            return redirect(back)
        result, order = customer.pay_bill(form.cleaned_data["expected_total"])
        if not result.ok:
            return _show(request, result, back)
        messages.success(request, result.message)
        return redirect(_url("restaurant:customer_dashboard", tab="orders"))
    return render(request, "restaurant/confirm.html", {
        "title": "Pay the bill", "back": back, "button": f"Pay {tk(total)}", "form": form,
        "intro": "Practice only: no real money moves. Your order is saved and the kitchen's stock goes down.",
        "lines": cart, "total": total,
    })
