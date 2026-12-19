"""
Tests for the Restaurant Management web app.   Run:  python manage.py test

Django makes a separate empty test database (test_restaurant), runs every test in
it, and deletes it at the end, so your real data is never touched.

Part 1 replays test_data/original-python-outputs.json: what the ORIGINAL Python
classes (users.py, Menu.py, Food_Item.py, orders.py, Resturent.py) did in 12
scenarios, recorded step by step. The Django app must end in the same state after
every step, except on the steps where the Python was wrong (FIXED below says what
changes and why). Part 2 checks the rules and fixes one by one. Part 3 opens the
pages like a browser would.
"""

import copy
import json
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import Client, TestCase
from django.urls import reverse

from . import services
from .forms import AddToCartForm, EmployeeForm, MenuItemForm, PersonForm
from .models import (MAX_PRICE, MAX_STOCK, CartItem, Customer, Employee, MenuItem, Order, OrderItem,
                     RestaurantAdmin, tk)

User = get_user_model()
PY = json.loads((Path(__file__).parent / "test_data" / "original-python-outputs.json").read_text())
PASSWORD = "Practice-pass-42"
MENU = [("Pizza", 450, 10), ("Burger", 250, 30), ("Coffee", 120, 50)]
EMPLOYEE = dict(name="Karim Uddin", phone="01700000001", email="karim@example.com", address="Agrabad",
                age="28", designation="Chef", salary=18000)


def make_admin(i=1):
    return services.open_admin(f"Admin {i}", f"a{i}@test.example", "01700000000", "Test road", PASSWORD)


def make_customer(i=1):
    return services.open_customer(f"Customer {i}", f"c{i}@test.example", "01800000000", "Test road", PASSWORD)


# ----- Part 1: replaying the original program ---------------------------------------

def python_outcome(step):
    """What the Python printed, in one word (None for 'view' steps)."""
    if step["crashed"]:
        return "crashed"   # the console program closed here and lost everything
    if step["step"].startswith(("view", "customer views")):
        return None
    out = step["output"]
    for text, word in (("Item Quantity exceeded", "too_many"), ("Item Not Found", "not_found"),
                       ("Item not found", "not_found"), ("Item Deleted", "deleted"),
                       ("Menu is empty", "empty_menu"), ("paid successfully", "paid"),
                       ("is added!!", "hired"), ("Item Added", "added")):
        if text in out:
            return word
    return "?"


def django_outcome(kind, result):
    if result is None:
        return None
    if result.ok:
        return {"add": "added", "new": "added", "delete": "deleted", "pay": "paid", "hire": "hired"}[kind]
    msg = result.message
    if " ready" in msg or "sold out" in msg:
        return "too_many"
    if "not found" in msg.lower():
        return "not_found"
    if msg.startswith("The menu is empty"):
        return "empty_menu"
    return "refused"


def python_snap(step):
    return {
        "menu": step["menu"],
        # Python kept the age as typed text, so compare ages as text.
        "employees": [e[:4] + [str(e[4])] + e[5:] for e in step["employees"]],
        "cart": step["cart"], "total": step["total"], "outcome": python_outcome(step),
    }


def snap(customer, outcome):
    return {
        "menu": [[i.name, i.price, i.quantity] for i in MenuItem.objects.on_menu()],
        "employees": [[e.name, e.email, e.phone, e.address, str(e.age), e.designation, e.salary]
                      for e in Employee.objects.order_by("id")],
        "cart": [[r.item.name, r.item.price, r.quantity] for r in customer.cart()],
        "total": customer.cart_total(), "outcome": outcome,
    }


def change(**values):
    """A fix: set these keys in the expected snapshot."""
    def apply(expected, previous):
        expected.update(copy.deepcopy(values))
        return expected
    return apply


def refused(expected, previous):
    """A fix where the app refuses the step, so nothing changes."""
    return dict(copy.deepcopy(previous), outcome="refused")


def unchanged_view(expected, previous):
    """A 'view' step right after a fixed step: same state as before it."""
    return dict(copy.deepcopy(previous), outcome=None)


def stock(pizza=10, burger=30, coffee=50):
    return [["Pizza", 450, pizza], ["Burger", 250, burger], ["Coffee", 120, coffee]]


# Steps where the app is meant to differ, because the Python had a bug there.
# scenario -> {step number: what changes}
FIXED = {
    # Python never took paid food off the menu's stock. Here 3 Pizzas and 1 Burger go.
    "order_and_pay": {i: change(menu=stock(pizza=7, burger=29)) for i in (4, 5, 6)},
    # Python let the cart hold 20 Pizzas when 10 were ready (it only checked the new 10).
    "too_many": {2: change(cart=[["Pizza", 450, 10]], total=4500, outcome="too_many"),
                 3: change(menu=stock(pizza=0))},
    # Python sold the same 10 Pizzas to customer 2 after customer 1 had paid for them.
    "stock_never_goes_down": {1: change(menu=stock(pizza=0)),
                              2: change(menu=stock(pizza=0), cart=[], total=0, outcome="too_many"),
                              3: change(menu=stock(pizza=0), outcome="refused")},
    # Python "paid" an empty cart: "Total Bill 0 paid successfully".
    "empty_cart": {1: change(outcome="refused")},
    # Python put -3 Burgers in the cart and "paid" -750 Tk.
    "negative_quantity": {0: refused, 1: unchanged_view, 2: refused},
    # Python put "Burger 0" in the cart.
    "zero_quantity": {0: refused},
    # Python listed Tea at 0 Tk with -5 ready, and CRASHED on "two" and on "12.45".
    "bad_numbers": {0: refused, 1: refused, 2: refused},
    # Python let "pizza" go on the menu twice; deleting PIZZA removed the first one
    # and left it in the customer's cart.
    "duplicate_item": {0: refused, 1: change(menu=stock()),
                       2: change(menu=[["Burger", 250, 30], ["Coffee", 120, 50]], cart=[], total=0),
                       3: unchanged_view},
    # Python added the same employee twice, and took "twenty" as an age and -500 as a salary.
    "employees": {3: refused, 4: refused},
}


class ReplayOriginalPython(TestCase):
    """Part 1: the same steps as the recording, compared step by step."""

    def setUp(self):
        self.admin = make_admin(1)
        self.customer = make_customer(1)
        self.other = make_customer(2)

    def add_menu(self):
        for name, price, qty in MENU:
            assert self.admin.add_new_item(name, price, qty).ok

    # Small helpers so the step lists read like the recording: (kind, action[, customer])
    def new(self, name, price, qty):
        return "new", lambda: self.admin.add_new_item(name, price, qty)

    def delete(self, name):
        return "delete", lambda: self.admin.remove_item(name)

    def add(self, name, qty, customer=None):
        return "add", lambda: (customer or self.customer).add_to_cart_by_name(name, qty), customer

    def pay(self, customer=None):
        return "pay", lambda: (customer or self.customer).pay_bill()[0], customer

    def view(self):
        return "view", lambda: None

    def hire(self, **changes):
        data = dict(EMPLOYEE, **changes)
        if str(data["age"]).isdigit():
            data["age"] = int(data["age"])   # the web form turns "28" into 28
        return "hire", lambda: self.admin.add_employee(**data)

    def run_scenario(self, name, steps, with_menu=True):
        if with_menu:
            self.add_menu()
        recorded = PY[name]
        self.assertEqual(len(recorded), len(steps), f"{name}: step count")
        previous = snap(self.customer, None)   # the state before the first step
        for i, (step, todo) in enumerate(zip(recorded, steps)):
            kind, action, who = (todo + (None,))[:3]
            with self.subTest(scenario=name, step=i, what=step["step"]):
                got = snap(who or self.customer, django_outcome(kind, action()))
                expected = python_snap(step)
                fix = FIXED.get(name, {}).get(i)
                if fix:
                    expected = fix(expected, previous)
                self.assertEqual(got, expected)
                previous = got

    def test_every_recorded_scenario_is_replayed(self):
        names = {n[len("test_"):] for n in dir(self) if n.startswith("test_") and n[5:] in PY}
        self.assertEqual(names, {k for k in PY if not k.startswith("_")})

    def test_menu_setup(self):
        self.run_scenario("menu_setup", [self.view()] + [self.new(*m) for m in MENU] + [self.view(), self.view()],
                          with_menu=False)

    def test_order_and_pay(self):
        self.run_scenario("order_and_pay", [self.add("pizza", 2), self.add("Burger", 1), self.add("PIZZA", 1),
                                            self.view(), self.pay(), self.view(), self.view()])

    def test_too_many(self):
        self.run_scenario("too_many", [self.add("Pizza", 11), self.add("Pizza", 10), self.add("Pizza", 10),
                                       self.pay()])

    def test_stock_never_goes_down(self):
        self.run_scenario("stock_never_goes_down", [self.add("Pizza", 10), self.pay(),
                                                    self.add("Pizza", 10, self.other), self.pay(self.other)])

    def test_not_found(self):
        self.run_scenario("not_found", [self.add("Pasta", 1)])

    def test_empty_cart(self):
        self.run_scenario("empty_cart", [self.view(), self.pay()])

    def test_negative_quantity(self):
        self.run_scenario("negative_quantity", [self.add("Burger", -3), self.view(), self.pay()])

    def test_zero_quantity(self):
        self.run_scenario("zero_quantity", [self.add("Burger", 0)])

    def test_bad_numbers(self):
        self.run_scenario("bad_numbers", [self.new("Tea", 0, -5), self.add("burger", "two"),
                                          self.new("Juice", "12.45", 5)])

    def test_duplicate_item(self):
        self.run_scenario("duplicate_item", [self.new("pizza", 500, 5), self.add("Pizza", 1), self.delete("PIZZA"),
                                             self.view()])

    def test_delete_items(self):
        self.run_scenario("delete_items", [self.delete("burger"), self.delete("Pasta"), self.delete("Pizza"),
                                           self.delete("Coffee"), self.delete("Coffee"), self.view()])

    def test_employees(self):
        self.run_scenario("employees", [self.view(), self.hire(), self.view(), self.hire(),
                                        self.hire(name="Sumi Akter", email="sumi@example.com", age="twenty",
                                                  designation="Waiter", salary=-500)])

    def test_fixed_steps_really_differ_from_python(self):
        """Every FIXED step must change something; otherwise it isn't a fix and should go."""
        for name, fixes in FIXED.items():
            for i, fix in fixes.items():
                if fix in (refused, unchanged_view):
                    continue
                expected = python_snap(PY[name][i])
                with self.subTest(scenario=name, step=i):
                    self.assertNotEqual(fix(copy.deepcopy(expected), None), python_snap(PY[name][i]))


# ----- Part 2: rules and fixes ------------------------------------------------------

class RulesAndFixes(TestCase):
    def setUp(self):
        self.admin = make_admin(1)
        self.customer = make_customer(1)
        self.admin.add_new_item("Pizza", 450, 10)
        self.pizza = MenuItem.objects.find_item("pizza")

    def test_tk_format(self):
        self.assertEqual(tk(0), "0 Tk")
        self.assertEqual(tk(4500), "4,500 Tk")
        self.assertEqual(tk(12345678), "1,23,45,678 Tk")

    def test_python_logins_had_no_password_and_forgot_the_cart(self):
        facts = PY["_facts"]
        self.assertNotIn("password", facts["admin_login_asks_for"])
        self.assertNotIn("password", facts["customer_login_asks_for"])
        self.assertEqual((facts["cart_items_before"], facts["cart_items_after_logging_in_again"]), (1, 0))
        # Here: a password is needed, and the cart is in the database.
        self.assertEqual(services.sign_in("admin", "a1@test.example", "")[0], None)
        self.customer.add_to_cart(self.pizza, 2)
        again = Customer.objects.get(pk=self.customer.pk)
        self.assertEqual(again.cart_count(), 2)

    def test_python_hid_age_designation_and_salary(self):
        shown = PY["employees"][2]["output"]
        self.assertIn("Karim Uddin", shown)
        for hidden in ("Chef", "18000", "28"):
            self.assertNotIn(hidden, shown)

    def test_duplicate_email_is_refused(self):
        form = PersonForm({"name": "X", "email": "C1@Test.Example", "phone": "01700000000", "address": "a",
                           "password1": PASSWORD, "password2": PASSWORD})
        self.assertFalse(form.is_valid())
        self.assertIn("already has an account", form.errors["email"][0])

    def test_sign_in_ignores_email_capitals_and_keeps_roles_apart(self):
        person, _ = services.sign_in("customer", "c1@test.example", PASSWORD)
        self.assertEqual(person, self.customer)
        person, error = services.sign_in("admin", "c1@test.example", PASSWORD)   # a customer, not an admin
        self.assertIsNone(person)
        self.assertIn("Wrong email or password for an admin account", error)

    def test_passwords_are_hashed(self):
        user = User.objects.get(username="a1@test.example")
        self.assertNotIn(PASSWORD, user.password)
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))

    def test_menu_item_rules(self):
        for args in (("Tea", 0, 5), ("Tea", -10, 5), ("Tea", 10, 0), ("Tea", MAX_PRICE + 1, 1),
                     ("Tea", 10, MAX_STOCK + 1), ("   ", 10, 1), ("Tea", 12.45, 1), ("Tea", "10", 1)):
            with self.subTest(args=args):
                self.assertFalse(self.admin.add_new_item(*args).ok)
        result = self.admin.add_new_item("  PIZZA ", 500, 1)
        self.assertFalse(result.ok)
        self.assertIn("already on the menu", result.message)
        self.assertTrue(self.admin.add_new_item("Beef   Tehari", 220, 5).ok)
        self.assertTrue(MenuItem.objects.filter(name="Beef Tehari").exists())

    def test_forms_take_commas_and_refuse_letters_and_decimals(self):
        form = MenuItemForm({"name": "Kacchi", "price": "1,200", "quantity": " 25 "})
        self.assertTrue(form.is_valid())
        self.assertEqual((form.cleaned_data["price"], form.cleaned_data["quantity"]), (1200, 25))
        form = MenuItemForm({"name": "Juice", "price": "12.45", "quantity": "5"})
        self.assertIn("whole number", form.errors["price"][0])
        for bad in ("abc", "1.5", "-3", "", "0", "two"):
            with self.subTest(bad=bad):
                self.assertFalse(AddToCartForm({"quantity": bad}).is_valid())

    def test_cart_counts_what_is_already_in_it(self):
        self.assertTrue(self.customer.add_to_cart(self.pizza, 6).ok)
        result = self.customer.add_to_cart(self.pizza, 5)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Only 10 Pizza ready, and 6 are already in your cart.")
        self.assertTrue(self.customer.add_to_cart(self.pizza, 4).ok)
        self.assertEqual(self.customer.cart_count(), 10)

    def test_quantity_must_be_a_whole_number_from_1(self):
        for bad in (0, -5, 1.5, True, "3"):
            with self.subTest(bad=bad):
                self.assertFalse(self.customer.add_to_cart(self.pizza, bad).ok)
        self.assertEqual(self.customer.cart_count(), 0)

    def test_paying_takes_stock_and_saves_the_order(self):
        self.admin.add_new_item("Borhani", 60, 20)
        self.customer.add_to_cart(self.pizza, 2)
        self.customer.add_to_cart(MenuItem.objects.find_item("borhani"), 3)
        result, order = self.customer.pay_bill(1080)
        self.assertTrue(result.ok)
        self.assertIn("1,080 Tk", result.message)
        self.assertEqual(order.number, f"ORD-{order.pk:06d}")
        self.assertEqual([(i.item_name, i.quantity, i.line_total) for i in order.items.order_by("id")],
                         [("Pizza", 2, 900), ("Borhani", 3, 180)])
        self.pizza.refresh_from_db()
        self.assertEqual(self.pizza.quantity, 8)
        self.assertEqual(MenuItem.objects.find_item("Borhani").quantity, 17)
        self.assertEqual(self.customer.cart_count(), 0)

    def test_paying_stops_if_the_kitchen_ran_out(self):
        self.customer.add_to_cart(self.pizza, 3)
        other = make_customer(2)
        other.add_to_cart(self.pizza, 8)
        self.assertTrue(other.pay_bill()[0].ok)          # 2 Pizzas left now
        result, order = self.customer.pay_bill()
        self.assertFalse(result.ok)
        self.assertIsNone(order)
        self.assertIn("only 2 are ready now", result.message)
        self.pizza.refresh_from_db()
        self.assertEqual(self.pizza.quantity, 2)
        self.assertEqual(Order.objects.count(), 1)

    def test_a_changed_price_stops_the_payment(self):
        self.customer.add_to_cart(self.pizza, 1)
        self.admin.update_item(self.pizza, 500, 10)
        result, order = self.customer.pay_bill(450)
        self.assertFalse(result.ok)
        self.assertIn("500 Tk", result.message)
        self.assertEqual(Order.objects.count(), 0)

    def test_a_changed_cart_stops_the_payment_without_blaming_a_price(self):
        self.customer.add_to_cart(self.pizza, 1)
        seen = self.customer.cart_total()              # 450 Tk on the confirm page
        self.customer.add_to_cart(self.pizza, 1)       # one more, from another tab
        result, order = self.customer.pay_bill(seen)
        self.assertFalse(result.ok)
        self.assertIsNone(order)
        self.assertNotIn("A price changed", result.message)   # no price changed
        self.assertIn("a price or your cart", result.message)
        self.assertIn("900 Tk", result.message)

    def test_the_same_email_at_the_same_moment_is_refused_not_a_crash(self):
        # The form's check is skipped here, as it is for the second of two quick clicks.
        with self.assertRaises(services.EmailTaken):
            services.open_customer("Twin", "c1@test.example", "01800000000", "Road", PASSWORD)
        self.assertEqual(Customer.objects.count(), 1)

    def test_the_same_employee_at_the_same_moment_is_refused_not_a_crash(self):
        karim = dict(EMPLOYEE, age=28)
        self.assertTrue(self.admin.add_employee(**karim).ok)
        # The second of two quick clicks passed the duplicate check before the first was saved.
        with mock.patch("django.db.models.query.QuerySet.exists", return_value=False):
            result = self.admin.add_employee(**karim)
        self.assertFalse(result.ok)
        self.assertIn("already on the list", result.message)
        self.assertEqual(Employee.objects.count(), 1)

    def test_deleting_an_item_takes_it_out_of_carts_and_old_bills_keep_it(self):
        self.customer.add_to_cart(self.pizza, 1)
        _, order = self.customer.pay_bill()
        other = make_customer(2)
        other.add_to_cart(self.pizza, 2)
        self.admin.update_item(self.pizza, 5, 9)
        result = self.admin.remove_item(self.pizza)
        self.assertEqual(result.message, "Pizza deleted. It was taken out of 1 cart.")
        self.assertFalse(CartItem.objects.exists())
        item = OrderItem.objects.get(order=order)
        self.assertEqual((item.item_name, item.price), ("Pizza", 450))
        self.assertFalse(self.admin.remove_item("Pizza").ok)

    def test_update_item(self):
        self.assertTrue(self.admin.update_item(self.pizza, 480, 0).ok)
        self.pizza.refresh_from_db()
        self.assertEqual((self.pizza.price, self.pizza.quantity), (480, 0))
        self.assertFalse(MenuItem.objects.ready().exists())
        self.assertEqual(self.customer.add_to_cart(self.pizza, 1).message, "Pizza is sold out.")
        self.assertFalse(self.admin.update_item(self.pizza, 0, 1).ok)

    def test_remove_from_cart(self):
        self.customer.add_to_cart(self.pizza, 3)
        self.assertTrue(self.customer.remove_from_cart(self.pizza).ok)
        self.assertEqual(self.customer.cart_count(), 0)
        self.assertFalse(self.customer.remove_from_cart(self.pizza).ok)

    def test_employee_rules(self):
        good = dict(name="Rafiq", phone="01900000001", email="Rafiq@Example.com", address="Ctg",
                    age=30, designation="Chef", salary=20000)
        self.assertTrue(self.admin.add_employee(**good).ok)
        self.assertEqual(Employee.objects.get().email, "rafiq@example.com")
        self.assertIn("already on the list", self.admin.add_employee(**dict(good, email="RAFIQ@example.com")).message)
        for bad in (dict(age=15), dict(age=101), dict(age="twenty"), dict(salary=0), dict(salary=-500),
                    dict(designation="  "), dict(name="")):
            with self.subTest(bad=bad):
                self.assertFalse(self.admin.add_employee(**dict(good, email="x@example.com", **bad)).ok)
        rafiq = Employee.objects.get()
        result = self.admin.update_employee(rafiq, **dict(good, salary=25000, designation="Head Chef"))
        self.assertTrue(result.ok)
        rafiq.refresh_from_db()
        self.assertEqual((rafiq.salary, rafiq.designation), (25000, "Head Chef"))
        self.assertTrue(self.admin.remove_employee(rafiq).ok)
        self.assertFalse(Employee.objects.exists())

    def test_employee_form(self):
        data = dict(name="Sumi", designation="Waiter", phone="01900000002", email="sumi@example.com",
                    address="Ctg", age="twenty", salary="-500")
        form = EmployeeForm(data)
        self.assertFalse(form.is_valid())
        self.assertIn("as a number", form.errors["age"][0])
        self.assertIn("can't be below 1", form.errors["salary"][0])
        form = EmployeeForm(dict(data, age="24", salary="12,000"))
        self.assertTrue(form.is_valid())
        self.assertEqual((form.cleaned_data["age"], form.cleaned_data["salary"]), (24, 12000))


# ----- Part 3: the pages -----------------------------------------------------------

class Pages(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()

    def sign_in(self, role, email):
        entry = "restaurant:admin" if role == "admin" else "restaurant:customer"
        r = self.client.post(reverse(entry), {"action": "signin", "email": email, "password": PASSWORD})
        self.assertRedirects(r, reverse(f"restaurant:{role}_dashboard"))

    def test_first_admin_then_the_page_closes(self):
        r = self.client.get(reverse("restaurant:home"))
        self.assertContains(r, "Admin panel")
        self.assertContains(r, "Customer panel")
        self.assertContains(r, "Create the first admin")
        r = self.client.post(reverse("restaurant:first_admin"), {
            "name": "Boss", "email": "Boss@Test.Example", "phone": "01711111111", "address": "Agrabad",
            "password1": PASSWORD, "password2": PASSWORD}, follow=True)
        self.assertContains(r, "Admin account created. Welcome, Boss.")
        self.assertContains(r, "The menu is empty.")
        self.client.post(reverse("restaurant:sign_out"))
        r = self.client.get(reverse("restaurant:first_admin"), follow=True)
        self.assertContains(r, "already has an admin")
        self.assertEqual(RestaurantAdmin.objects.count(), 1)

    def test_admin_menu_pages(self):
        make_admin(1)
        self.sign_in("admin", "a1@test.example")
        dash = reverse("restaurant:admin_dashboard")
        r = self.client.post(dash, {"action": "add_item", "name": "Pizza", "price": "450", "quantity": "10"},
                             follow=True)
        self.assertContains(r, "Pizza added to the menu.")
        r = self.client.post(dash, {"action": "add_item", "name": "pizza", "price": "1", "quantity": "1"})
        self.assertContains(r, "pizza is already on the menu.")
        r = self.client.post(dash, {"action": "add_item", "name": "Juice", "price": "12.45", "quantity": "5"})
        self.assertContains(r, "Use a whole number for the price")
        pizza = MenuItem.objects.get(name="Pizza")
        r = self.client.post(reverse("restaurant:item_edit", args=[pizza.pk]), {"price": "480", "quantity": "0"},
                             follow=True)
        self.assertContains(r, "Sold out")
        self.assertContains(r, "480 Tk")
        r = self.client.get(reverse("restaurant:item_delete", args=[pizza.pk]))
        self.assertContains(r, "Delete Pizza?")
        r = self.client.post(reverse("restaurant:item_delete", args=[pizza.pk]), follow=True)
        self.assertContains(r, "Pizza deleted.")
        for tab in ("menu", "add_item", "employees", "add_employee", "orders", "admins"):
            self.assertEqual(self.client.get(dash + f"?tab={tab}").status_code, 200)

    def test_admin_employee_pages(self):
        make_admin(1)
        self.sign_in("admin", "a1@test.example")
        dash = reverse("restaurant:admin_dashboard")
        data = {"action": "add_employee", "name": "Karim Uddin", "designation": "Chef", "phone": "01700000001",
                "email": "karim@example.com", "address": "Agrabad", "age": "twenty", "salary": "18,000"}
        r = self.client.post(dash, data)
        self.assertContains(r, "Enter the age as a number.")
        r = self.client.post(dash, dict(data, age="28"), follow=True)
        self.assertContains(r, "Karim Uddin is added.")
        self.assertContains(r, "Chef")                 # Python's list never showed these three
        self.assertContains(r, "18,000 Tk")
        self.assertContains(r, "<td class=\"num\">28</td>", html=False)
        karim = Employee.objects.get()
        r = self.client.post(reverse("restaurant:employee_edit", args=[karim.pk]),
                             dict(data, age="29", salary="20000", designation="Head Chef"), follow=True)
        self.assertContains(r, "Karim Uddin&#x27;s details are saved.")
        self.assertContains(r, "20,000 Tk")
        r = self.client.get(reverse("restaurant:employee_remove", args=[karim.pk]))
        self.assertContains(r, "Remove Karim Uddin?")
        r = self.client.post(reverse("restaurant:employee_remove", args=[karim.pk]), follow=True)
        self.assertContains(r, "Karim Uddin removed from the employee list.")
        self.assertContains(r, "There is no employee yet.")

    def test_admin_adds_another_admin(self):
        make_admin(1)
        self.sign_in("admin", "a1@test.example")
        r = self.client.post(reverse("restaurant:admin_dashboard"), {
            "action": "add_admin", "name": "Second", "email": "a2@test.example", "phone": "01722222222",
            "address": "Khulshi", "password1": PASSWORD, "password2": PASSWORD}, follow=True)
        self.assertContains(r, "Second can now sign in as an admin.")
        self.client.post(reverse("restaurant:sign_out"))
        self.sign_in("admin", "a2@test.example")

    def test_customer_signup_order_and_pay(self):
        admin = make_admin(1)
        admin.add_new_item("Pizza", 450, 10)
        r = self.client.post(reverse("restaurant:customer"), {
            "action": "signup", "name": "New Person", "email": "New@Test.Example", "phone": "01711111111",
            "address": "Agrabad", "password1": PASSWORD, "password2": PASSWORD}, follow=True)
        self.assertContains(r, "Account created. Welcome New Person")
        self.assertContains(r, "Pizza")
        pizza = MenuItem.objects.get(name="Pizza")
        r = self.client.post(reverse("restaurant:cart_add", args=[pizza.pk]), {"quantity": "2"}, follow=True)
        self.assertContains(r, "Added 2 Pizza to your cart.")
        r = self.client.post(reverse("restaurant:cart_add", args=[pizza.pk]), {"quantity": "abc"}, follow=True)
        self.assertContains(r, "Enter the quantity as a number.")
        r = self.client.post(reverse("restaurant:customer_dashboard"), {"action": "by_name", "name": "PIZZA",
                                                                        "quantity": "9"})
        self.assertContains(r, "Only 10 Pizza ready, and 2 are already in your cart.")
        r = self.client.post(reverse("restaurant:customer_dashboard"), {"action": "by_name", "name": "Pasta",
                                                                        "quantity": "1"})
        self.assertContains(r, "Item not found.")
        # The cart is kept after signing out (Python lost it at Exit).
        self.client.post(reverse("restaurant:sign_out"))
        self.sign_in("customer", "new@test.example")
        r = self.client.get(reverse("restaurant:customer_dashboard") + "?tab=cart")
        self.assertContains(r, "900 Tk")
        r = self.client.get(reverse("restaurant:customer_pay"))
        self.assertContains(r, "Total bill")
        r = self.client.post(reverse("restaurant:customer_pay"), {"expected_total": "900"}, follow=True)
        self.assertContains(r, "Total bill 900 Tk paid successfully.")
        self.assertContains(r, "ORD-")
        pizza.refresh_from_db()
        self.assertEqual(pizza.quantity, 8)
        r = self.client.get(reverse("restaurant:customer_pay"), follow=True)
        self.assertContains(r, "Your cart is empty.")

    def test_admin_sees_orders_and_sales_today(self):
        admin = make_admin(1)
        admin.add_new_item("Pizza", 450, 10)
        customer = make_customer(1)
        customer.add_to_cart(MenuItem.objects.get(name="Pizza"), 3)
        customer.pay_bill()
        self.sign_in("admin", "a1@test.example")
        r = self.client.get(reverse("restaurant:admin_dashboard"))
        self.assertContains(r, "Sales today (1 order)")
        self.assertContains(r, "1,350 Tk")
        r = self.client.get(reverse("restaurant:admin_dashboard") + "?tab=orders")
        self.assertContains(r, "Customer 1")
        self.assertContains(r, "3 × Pizza at 450 Tk")

    def test_sold_out_items_are_marked_for_customers(self):
        admin = make_admin(1)
        admin.add_new_item("Firni", 70, 1)
        admin.update_item(MenuItem.objects.get(name="Firni"), 70, 0)
        make_customer(1)
        self.sign_in("customer", "c1@test.example")
        r = self.client.get(reverse("restaurant:customer_dashboard"))
        self.assertContains(r, "Firni")
        self.assertContains(r, "Sold out")
        self.assertNotContains(r, "Quantity of Firni")

    def test_roles_are_kept_apart(self):
        make_admin(1)
        make_customer(1)
        r = self.client.get(reverse("restaurant:admin_dashboard"))
        self.assertRedirects(r, reverse("restaurant:admin"))
        self.sign_in("customer", "c1@test.example")
        r = self.client.get(reverse("restaurant:admin_dashboard"))
        self.assertRedirects(r, reverse("restaurant:admin"))
        r = self.client.post(reverse("restaurant:admin"), {"email": "c1@test.example", "password": PASSWORD})
        self.assertContains(r, "Wrong email or password for an admin account.")

    def test_a_double_click_on_sign_up_shows_a_message_not_an_error_page(self):
        make_customer(1)
        # The second click's form check ran before the first click's account was saved.
        with mock.patch.object(PersonForm, "clean_email", lambda form: form.cleaned_data["email"].strip().lower()):
            r = self.client.post(reverse("restaurant:customer"), {
                "action": "signup", "name": "Twin", "email": "c1@test.example", "phone": "01711111111",
                "address": "Agrabad", "password1": PASSWORD, "password2": PASSWORD})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "This email already has an account.")
        self.assertEqual(Customer.objects.count(), 1)

    def test_sign_in_waits_after_three_wrong_tries(self):
        make_customer(1)
        for _ in range(3):
            r = self.client.post(reverse("restaurant:customer"), {"action": "signin", "email": "c1@test.example",
                                                                  "password": "wrong-password"})
        self.assertContains(r, "Too many wrong tries")
        r = self.client.post(reverse("restaurant:customer"), {"action": "signin", "email": "c1@test.example",
                                                              "password": PASSWORD})
        self.assertContains(r, "Too many wrong tries")

    def test_names_are_escaped(self):
        make_admin(1).add_new_item("<script>alert(1)</script>", 10, 1)
        make_customer(1)
        self.sign_in("customer", "c1@test.example")
        r = self.client.get(reverse("restaurant:customer_dashboard"))
        self.assertNotContains(r, "<script>alert(1)</script>")
        self.assertContains(r, "&lt;script&gt;")

    def test_forms_need_the_csrf_token(self):
        admin = make_admin(1)
        admin.add_new_item("Pizza", 450, 10)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(make_customer(1).user)
        pizza = MenuItem.objects.get(name="Pizza")
        self.assertEqual(strict.post(reverse("restaurant:cart_add", args=[pizza.pk]), {"quantity": "1"}).status_code,
                         403)

    def test_sign_out_and_cart_actions_need_post(self):
        make_admin(1).add_new_item("Pizza", 450, 10)
        make_customer(1)
        self.sign_in("customer", "c1@test.example")
        self.assertEqual(self.client.get(reverse("restaurant:sign_out")).status_code, 405)
        pizza = MenuItem.objects.get(name="Pizza")
        self.assertEqual(self.client.get(reverse("restaurant:cart_add", args=[pizza.pk])).status_code, 405)


class SeedDemo(TestCase):
    def test_seed_reset_and_empty(self):
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(RestaurantAdmin.objects.count(), 1)
        self.assertEqual(Customer.objects.count(), 2)
        self.assertEqual(Employee.objects.count(), 4)
        self.assertEqual(MenuItem.objects.on_menu().count(), 9)
        self.assertEqual(MenuItem.objects.find_item("Firni").quantity, 0)
        self.assertEqual(MenuItem.objects.find_item("Kacchi Biryani").quantity, 23)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(CartItem.objects.count(), 2)
        self.assertTrue(services.sign_in("admin", "admin@example.com", "demo1234")[0])
        call_command("seed_demo", "--reset", "--yes", stdout=StringIO())
        self.assertEqual(Order.objects.count(), 1)
        call_command("seed_demo", "--empty", "--yes", stdout=StringIO())
        self.assertEqual((RestaurantAdmin.objects.count(), Customer.objects.count(), MenuItem.objects.count(),
                          Employee.objects.count(), User.objects.count()), (0, 0, 0, 0, 0))

    def test_reset_with_no_answer_deletes_nothing_instead_of_crashing(self):
        call_command("seed_demo", stdout=StringIO())
        with mock.patch("builtins.input", side_effect=EOFError):   # stdin piped or redirected
            with self.assertRaisesMessage(CommandError, "Nothing was deleted"):
                call_command("seed_demo", "--reset", stdout=StringIO())
        self.assertEqual(Order.objects.count(), 1)

    def test_refuses_when_only_employees_are_left(self):
        make_admin(1).add_employee(**dict(EMPLOYEE, email="staff1@example.com", age=28))
        RestaurantAdmin.objects.all().delete()
        with self.assertRaisesMessage(CommandError, "already has data"):
            call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Employee.objects.count(), 1)

    def test_reset_keeps_the_data_if_a_demo_email_is_taken(self):
        call_command("seed_demo", stdout=StringIO())
        # e.g. "createsuperuser" was given admin@example.com; wipe keeps superusers.
        User.objects.filter(username="admin@example.com").update(is_superuser=True)
        with self.assertRaisesMessage(CommandError, "admin@example.com"):
            call_command("seed_demo", "--reset", "--yes", stdout=StringIO())
        self.assertEqual((Customer.objects.count(), Order.objects.count(), MenuItem.objects.count()), (2, 1, 9))
