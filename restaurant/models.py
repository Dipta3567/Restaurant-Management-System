"""
Restaurant database tables (Django models), and all the rules.

Each class with a table becomes a table in MySQL when you run `migrate`.
They match the classes in the original Python program:

    Resturent.py  class Restaurent     -> no table: the database itself is the restaurant,
                                          and its name comes from RESTAURANT_NAME in .env
    users.py      class User(ABC)      -> class Person           (abstract: no table of its own)
    users.py      class Admin          -> class RestaurantAdmin  ("Admin" is easy to mix up with
                                                                  Django's own admin site)
    users.py      class Employee       -> class Employee
    users.py      class Customer       -> class Customer
    Food_Item.py  class FoodItem       -> class MenuItem
    Menu.py       class Menu           -> MenuItem.objects (on_menu(), find_item())
    orders.py     class Order          -> class CartItem          (one row per item in a cart)
    (new)                              -> class Order and class OrderItem (paid bills, kept forever)

Email and password live in Django's built-in User table (django.contrib.auth),
which stores only a salted hash of the password. RestaurantAdmin and Customer each
point to one User with a OneToOneField. Employees don't sign in (as in the
original), so they are a plain table.

The methods return a Result instead of print()-ing, and the views show its
message on the page. Every method that changes stock or money runs inside a
database transaction and locks the rows it changes (select_for_update), so two
customers can't both buy the last plate. Rows are always locked in the same
order: Customer, then MenuItem, then CartItem, so two requests can never wait
for each other forever (a deadlock).
"""

from dataclasses import dataclass

from django.conf import settings
from django.db import IntegrityError, models
from django.db import transaction as db
from django.db.models import F, Sum

# ----- The limits (the original program had none) -----------------------------------

MAX_PRICE = 100_000        # 1 lakh Taka for one plate
MAX_STOCK = 10_000         # plates of one item that can be ready
MAX_SALARY = 1_000_000     # 10 lakh Taka a month
MIN_AGE, MAX_AGE = 16, 100
NAME_MAX = 60


@dataclass
class Result:
    """What every action gives back. ok: did it work. message: for the page."""
    ok: bool
    message: str


def tk(n):
    """1234567 -> '12,34,567 Tk' (Bangladeshi grouping)."""
    n = int(n)
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if n < 0 else "") + s + " Tk"


def clean_name(name):
    """'  chicken   burger ' -> 'chicken burger'. Python compared names with
    .lower(), so 'PIZZA' found 'Pizza'; here extra spaces don't matter either."""
    return " ".join((name or "").split())


def _whole(value, low, high, what):
    """Last safety check on a number. The forms check it first with friendlier
    messages; this is here so calling a method directly can't skip it.
    (Python took -3 as a quantity, and the bill came to -750 Tk.)"""
    if isinstance(value, bool) or not isinstance(value, int):
        return f"The {what} must be a whole number."
    if value < low:
        return f"The {what} must be at least {low}."
    if value > high:
        return f"The {what} can be at most {high:,}."
    return None


# ----- People who sign in -------------------------------------------------------------

class Person(models.Model):
    """Python: class User(ABC) with name, phone, email, address.
    abstract = True: no table of its own; RestaurantAdmin and Customer each get these
    columns. Email and password are in Django's User row (user.username is the email
    in lower case). Python had no password at all."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="%(class)s")
    name = models.CharField(max_length=60)
    phone = models.CharField(max_length=20)
    address = models.CharField(max_length=120)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name

    @property
    def email(self):
        return self.user.email


class RestaurantAdmin(Person):
    """Python: class Admin(User). Python's admin "login" only asked for a name, email,
    phone and address, so anyone could add or delete food and read every salary.
    Here an admin signs in with a password."""

    class Meta:
        db_table = "restaurant_admin"

    # ----- Menu (Python: add_new_item, remove_item, view_items) -----

    @db.atomic
    def add_new_item(self, name, price, quantity):
        """Python: Admin.add_new_item(restaurant, item) -> Menu.add_menu_item(item).
        Python took the same name twice, a price of 0 and a quantity of -5."""
        name = clean_name(name)
        if not name:
            return Result(False, "Enter the item's name.")
        if len(name) > NAME_MAX:
            return Result(False, f"An item name can be at most {NAME_MAX} characters.")
        error = _whole(price, 1, MAX_PRICE, "price") or _whole(quantity, 1, MAX_STOCK, "quantity")
        if error:
            return Result(False, error)
        # One add at a time, so two admins can't both add "Pizza" at the same moment.
        list(RestaurantAdmin.objects.select_for_update().order_by("id"))
        if MenuItem.objects.find_item(name):
            return Result(False, f"{name} is already on the menu. Change its price or quantity in the menu instead.")
        MenuItem.objects.create(name=name, price=price, quantity=quantity)
        return Result(True, f"{name} added to the menu.")   # Python: "Item Added"

    @db.atomic
    def update_item(self, item, price, quantity):
        """New: change the price, or how many plates are ready (0 means sold out).
        (Python had no way to restock; an admin had to delete and add again.)"""
        error = _whole(price, 1, MAX_PRICE, "price") or _whole(quantity, 0, MAX_STOCK, "quantity")
        if error:
            return Result(False, error)
        item = MenuItem.objects.select_for_update().filter(pk=item.pk, is_listed=True).first()
        if item is None:
            return Result(False, "Item not found.")
        item.price, item.quantity = price, quantity
        item.save(update_fields=["price", "quantity"])
        return Result(True, f"{item.name} now costs {tk(price)}, with {quantity} ready.")

    @db.atomic
    def remove_item(self, item_or_name):
        """Python: Admin.remove_item(restaurant, name) -> Menu.remove_item(name).
        Python removed the FIRST item with that name and left it in the cart, so a
        customer could still pay for food that was off the menu. Here it leaves every
        cart too. The row stays (is_listed=False) so old bills still show it."""
        if not MenuItem.objects.on_menu().exists():
            return Result(False, "The menu is empty.")          # Python: "Menu is empty!!"
        if isinstance(item_or_name, MenuItem):
            item = MenuItem.objects.on_menu().filter(pk=item_or_name.pk).first()
        else:
            item = MenuItem.objects.find_item(item_or_name)
        if item is None:
            return Result(False, "Item not found.")              # Python: "Item not found"
        item = MenuItem.objects.select_for_update().get(pk=item.pk)
        item.is_listed = False
        item.save(update_fields=["is_listed"])
        removed = CartItem.objects.filter(item=item).delete()[0]
        note = f" It was taken out of {removed} cart{'s' if removed != 1 else ''}." if removed else ""
        return Result(True, f"{item.name} deleted.{note}")         # Python: "Item Deleted"

    # ----- Employees (Python: add_employee, view_employee) -----

    def add_employee(self, name, phone, email, address, age, designation, salary):
        """Python: Admin.add_employee(restaurant, employee) -> Restaurent.add_employee.
        Python took any text as the age, a minus salary, and the same person twice."""
        return Employee.save_details(None, name, phone, email, address, age, designation, salary)

    def update_employee(self, employee, name, phone, email, address, age, designation, salary):
        """New: change an employee's details (a new salary or designation, say)."""
        return Employee.save_details(employee, name, phone, email, address, age, designation, salary)

    @db.atomic
    def remove_employee(self, employee):
        """New: Python could add employees but never remove one."""
        deleted = Employee.objects.filter(pk=employee.pk).delete()[0]
        if not deleted:
            return Result(False, "Employee not found.")
        return Result(True, f"{employee.name} removed from the employee list.")

    def view_employee(self):
        """Python: Restaurent.view_employee() printed name, email, phone and address,
        but never the age, designation or salary it had asked for."""
        return Employee.objects.order_by("id")


class Customer(Person):
    """Python: class Customer(User) with cart = Order(). Python made a new Customer
    every time someone "logged in", so the cart was lost at Exit. Here the cart is
    saved with the account."""

    class Meta:
        db_table = "customer"

    # ----- Cart (Python: orders.py class Order) -----

    def cart(self):
        return self.cart_items.select_related("item").order_by("id")

    def cart_count(self):
        return self.cart_items.aggregate(n=Sum("quantity"))["n"] or 0

    def cart_total(self):
        """Python: Order.total_price, sum(item.price * quantity). Today's price is used."""
        return sum(row.line_total for row in self.cart())

    @db.atomic
    def add_to_cart(self, item, quantity):
        """Python: Customer.add_to_cart(restaurant, item_name, quantity).
        Python only checked the new quantity against the stock, so adding 10 Pizzas
        twice put 20 in the cart when only 10 were ready. Here what is already in the
        cart counts too."""
        error = _whole(quantity, 1, MAX_STOCK, "quantity")   # Python took 0 and -3
        if error:
            return Result(False, error)
        Customer.objects.select_for_update().get(pk=self.pk)
        item = MenuItem.objects.select_for_update().filter(pk=item.pk, is_listed=True).first()
        if item is None:
            return Result(False, "Item not found.")          # Python: "Item Not Found"
        row = self.cart_items.select_for_update().filter(item=item).first()
        already = row.quantity if row else 0
        if already + quantity > item.quantity:                # Python: "Item Quantity exceeded!!!"
            if item.quantity == 0:
                return Result(False, f"{item.name} is sold out.")
            if already:
                return Result(False, f"Only {item.quantity} {item.name} ready, and {already} "
                                     f"{'is' if already == 1 else 'are'} already in your cart.")
            return Result(False, f"Only {item.quantity} {item.name} ready. You asked for {quantity}.")
        if row:
            row.quantity = F("quantity") + quantity
            row.save(update_fields=["quantity"])
        else:
            CartItem.objects.create(customer=self, item=item, quantity=quantity)
        return Result(True, f"Added {quantity} {item.name} to your cart.")   # Python: "Item Added"

    def add_to_cart_by_name(self, name, quantity):
        """Python asked "Enter Item Name" (capitals didn't matter)."""
        item = MenuItem.objects.find_item(name)
        if item is None:
            return Result(False, "Item not found.")
        return self.add_to_cart(item, quantity)

    @db.atomic
    def remove_from_cart(self, item):
        """New: Python's Order.remove(item) existed but was never on the menu."""
        Customer.objects.select_for_update().get(pk=self.pk)
        deleted = self.cart_items.filter(item_id=item.pk).delete()[0]
        if not deleted:
            return Result(False, "That item isn't in your cart.")
        return Result(True, f"Took {item.name} out of your cart.")

    @db.atomic
    def pay_bill(self, expected_total=None):
        """Python: Customer.pay_bill(): "Total Bill X paid successfully", then cart.clear().
        Python "paid" an empty cart (0 Tk) and a minus one (-750 Tk), and never took
        the food off the menu's stock, so the next customer could order the same 10
        Pizzas again. Here the stock goes down when the bill is paid, the bill is saved
        as an Order, and nothing is paid if there isn't enough food left.
        expected_total is the total the customer saw on the confirm page; if a price
        or the cart changed since then, nothing is paid."""
        Customer.objects.select_for_update().get(pk=self.pk)
        item_ids = sorted(set(self.cart_items.values_list("item_id", flat=True)))
        items = {i.pk: i for i in MenuItem.objects.select_for_update().filter(pk__in=item_ids).order_by("id")}
        rows = list(self.cart_items.select_for_update().order_by("id"))
        if not rows:
            return Result(False, "Your cart is empty."), None
        for r in rows:
            r.item = items[r.item_id]
            if r.quantity > r.item.quantity:
                left = "it is sold out" if r.item.quantity == 0 else f"only {r.item.quantity} are ready"
                return Result(False, f"You have {r.quantity} {r.item.name} in your cart, but {left} now. "
                                     f"Take it out of your cart and add it again."), None
        total = sum(r.line_total for r in rows)
        if expected_total is not None and expected_total != total:
            # The cart can change in another tab too, so don't blame a price change.
            return Result(False, f"Your bill changed after you opened it (a price or your cart). "
                                 f"Your total is now {tk(total)}. Check your cart and pay again."), None
        order = Order.objects.create(customer=self, total=total)
        for r in rows:
            OrderItem.objects.create(order=order, item=r.item, item_name=r.item.name, price=r.item.price,
                                     quantity=r.quantity, line_total=r.line_total)
            MenuItem.objects.filter(pk=r.item.pk).update(quantity=F("quantity") - r.quantity)
        self.cart_items.all().delete()
        return Result(True, f"Total bill {tk(total)} paid successfully. Your order number is {order.number}."), order

    def orders(self):
        return self.order_set.prefetch_related("items").order_by("-id")


# ----- Employees ------------------------------------------------------------------------

class Employee(models.Model):
    """Python: class Employee(User) with age, designation and salary. Employees never
    signed in, in the original either, so this is a plain table with no password."""

    name = models.CharField(max_length=60)
    phone = models.CharField(max_length=20)
    email = models.CharField(max_length=100, unique=True)   # always saved in lower case
    address = models.CharField(max_length=120)
    age = models.PositiveSmallIntegerField()
    designation = models.CharField(max_length=40)
    salary = models.PositiveIntegerField(help_text="Taka a month")
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "employee"

    def __str__(self):
        return f"{self.name} ({self.designation})"

    @classmethod
    @db.atomic
    def save_details(cls, employee, name, phone, email, address, age, designation, salary):
        """Add a new employee (employee=None) or change one."""
        name, designation = clean_name(name), clean_name(designation)
        email = (email or "").strip().lower()
        if not name:
            return Result(False, "Enter the employee's name.")
        if not designation:
            return Result(False, "Enter the employee's designation, like Chef or Waiter.")
        if not email:
            return Result(False, "Enter the employee's email.")
        error = _whole(age, MIN_AGE, MAX_AGE, "age") or _whole(salary, 1, MAX_SALARY, "salary")
        if error:
            return Result(False, error)
        same = cls.objects.select_for_update().filter(email=email)
        if employee is not None:
            same = same.exclude(pk=employee.pk)
        if same.exists():
            return Result(False, f"An employee with the email {email} is already on the list.")
        if employee is None:
            employee = cls()
        else:
            employee = cls.objects.select_for_update().filter(pk=employee.pk).first()
            if employee is None:
                return Result(False, "Employee not found.")
        employee.name, employee.phone, employee.email, employee.address = name, clean_name(phone), email, \
            clean_name(address)
        employee.age, employee.designation, employee.salary = age, designation, salary
        is_new = employee.pk is None
        try:
            # The check above can't stop two adds of the same email at the same
            # moment (a double click); the unique column does, and this savepoint
            # turns that into a message instead of a crash.
            with db.atomic():
                employee.save()
        except IntegrityError:
            return Result(False, f"An employee with the email {email} is already on the list.")
        # Python: f"{employee.name} is added!!"
        return Result(True, f"{name} is added." if is_new else f"{name}'s details are saved.")


# ----- The menu ---------------------------------------------------------------------------

class MenuQuerySet(models.QuerySet):
    def on_menu(self):
        """Python: Menu.items, every item on the menu (sold-out ones too)."""
        return self.filter(is_listed=True).order_by("id")

    def ready(self):
        """Items a customer can order now (at least one plate ready)."""
        return self.on_menu().filter(quantity__gt=0)

    def find_item(self, name):
        """Python: Menu.find_item(item_name), capitals ignored."""
        return self.on_menu().filter(name__iexact=clean_name(name)).first()


class MenuItem(models.Model):
    """Python: class FoodItem(name, price, quan). Python did int(price), so 12.45
    became 12, and typing 12.45 at the prompt crashed the program."""

    name = models.CharField(max_length=NAME_MAX)
    price = models.PositiveIntegerField()
    # How many plates are ready. It goes down when a bill is paid (Python never took
    # anything off, so the same 10 Pizzas could be sold again and again).
    quantity = models.PositiveIntegerField()
    # False once an admin deletes it. The row stays so old bills still show it.
    is_listed = models.BooleanField(default=True)
    added_at = models.DateTimeField(auto_now_add=True)

    objects = MenuQuerySet.as_manager()

    class Meta:
        db_table = "menu_item"
        indexes = [models.Index(fields=["is_listed", "name"])]

    def __str__(self):
        return self.name


class CartItem(models.Model):
    """Python: Order.items, a dict {item: quantity}. One row per item in a cart."""

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="cart_items")
    item = models.ForeignKey(MenuItem, on_delete=models.CASCADE, related_name="in_carts")
    quantity = models.PositiveIntegerField()
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "cart_item"
        constraints = [models.UniqueConstraint(fields=["customer", "item"], name="one_row_per_item_per_cart")]

    @property
    def line_total(self):
        return self.item.price * self.quantity


class Order(models.Model):
    """New: a paid bill. Python cleared the cart and forgot it."""

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
    total = models.BigIntegerField()
    paid_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "food_order"   # "order" is a word MySQL keeps for itself

    @property
    def number(self):
        return f"ORD-{self.pk:06d}"

    def __str__(self):
        return self.number


class OrderItem(models.Model):
    """One line of a paid bill. The name and price are copied, so the bill stays the
    same even if an admin later changes the price or deletes the item."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    item = models.ForeignKey(MenuItem, on_delete=models.SET_NULL, null=True, related_name="+")
    item_name = models.CharField(max_length=NAME_MAX)
    price = models.PositiveIntegerField()
    quantity = models.PositiveIntegerField()
    line_total = models.BigIntegerField()

    class Meta:
        db_table = "order_item"
