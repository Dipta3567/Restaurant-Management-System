"""
python manage.py seed_demo            fill the restaurant with a made-up admin, customers, menu and staff
python manage.py seed_demo --reset    delete everything, then add the demo again
python manage.py seed_demo --empty    delete everything and leave it empty
Add --yes to skip the "are you sure?" question.

All names, emails, phone numbers and addresses here are made up. Django
superusers made with createsuperuser are never deleted by this command.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction as db_transaction

from restaurant import services
from restaurant.models import CartItem, Customer, Employee, MenuItem, Order, OrderItem, RestaurantAdmin

User = get_user_model()

DEMO_PASSWORD = "demo1234"
DEMO_ADMIN = {"name": "Tanvir Ahmed", "email": "admin@example.com", "phone": "01700000001",
              "address": "Agrabad, Chattogram"}
# (name, price in Tk, plates ready). The last one is sold out, so that badge shows.
DEMO_MENU = [("Kacchi Biryani", 380, 25), ("Beef Tehari", 220, 30), ("Chicken Burger", 250, 20),
             ("Pizza", 450, 10), ("Chicken Fry", 150, 40), ("Fuchka", 80, 50), ("Borhani", 60, 60),
             ("Mango Lassi", 120, 30), ("Firni", 70, 0)]
DEMO_STAFF = [
    {"name": "Rafiq Mia", "designation": "Head Chef", "age": 41, "salary": 35000},
    {"name": "Nasrin Sultana", "designation": "Chef", "age": 29, "salary": 22000},
    {"name": "Jamal Hossain", "designation": "Waiter", "age": 23, "salary": 12000},
    {"name": "Shila Das", "designation": "Cashier", "age": 26, "salary": 15000},
]
DEMO_CUSTOMERS = [
    {"name": "Arif Hossain", "phone": "01800000001", "address": "GEC Circle, Chattogram"},
    {"name": "Farhana Akter", "phone": "01800000002", "address": "Chawkbazar, Chattogram"},
]


def customer_email(i):
    return f"customer{i}@example.com"


class Command(BaseCommand):
    help = "Fill the restaurant with made-up demo data (or wipe it with --reset / --empty)."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--reset", action="store_true", help="Delete everything, then add the demo.")
        group.add_argument("--empty", action="store_true", help="Delete everything and add nothing.")
        parser.add_argument("--yes", action="store_true", help="Don't ask before deleting.")

    def handle(self, *args, **opts):
        wiping = opts["reset"] or opts["empty"]
        if wiping and not opts["yes"]:
            try:
                answer = input("This deletes every admin, customer, employee, menu item, cart and order. "
                               "Type yes to go on: ")
            except EOFError:   # no keyboard to answer from (input piped or redirected)
                answer = ""
            if answer.strip().lower() != "yes":
                raise CommandError("Nothing was deleted. (Add --yes to skip the question.)")
        if not wiping and (RestaurantAdmin.objects.exists() or Customer.objects.exists()
                           or MenuItem.objects.exists() or Employee.objects.exists()):
            raise CommandError("The restaurant already has data. Use --reset to delete it and add the demo.")
        # One transaction: if adding the demo fails, the wipe is undone too.
        with db_transaction.atomic():
            if wiping:
                self.wipe()
            if opts["empty"]:
                self.stdout.write(self.style.SUCCESS("Everything is deleted. The restaurant is empty."))
                return
            self.fill()
        self.stdout.write(self.style.SUCCESS(
            f"Demo added. Sign in as {DEMO_ADMIN['email']} (admin) or {customer_email(1)} (customer), "
            f"password {DEMO_PASSWORD}."))

    @db_transaction.atomic
    def wipe(self):
        OrderItem.objects.all().delete()
        Order.objects.all().delete()
        CartItem.objects.all().delete()
        MenuItem.objects.all().delete()
        Employee.objects.all().delete()
        user_ids = list(RestaurantAdmin.objects.values_list("user_id", flat=True)) + \
            list(Customer.objects.values_list("user_id", flat=True))
        RestaurantAdmin.objects.all().delete()
        Customer.objects.all().delete()
        User.objects.filter(id__in=user_ids, is_superuser=False).delete()

    @db_transaction.atomic
    def fill(self):
        # A superuser (kept by wipe) or another account may already use a demo email.
        demo_emails = [DEMO_ADMIN["email"]] + [customer_email(i) for i in range(1, len(DEMO_CUSTOMERS) + 1)]
        taken = sorted(User.objects.filter(username__in=demo_emails).values_list("username", flat=True))
        if taken:
            raise CommandError(f"These demo emails already belong to other accounts: {', '.join(taken)}. "
                               f"Delete or rename those accounts, then run the command again.")
        admin = services.open_admin(DEMO_ADMIN["name"], DEMO_ADMIN["email"], DEMO_ADMIN["phone"],
                                    DEMO_ADMIN["address"], DEMO_PASSWORD)
        for name, price, qty in DEMO_MENU:
            result = admin.add_new_item(name, price, max(qty, 1))
            assert result.ok, result.message
            if qty == 0:
                assert admin.update_item(MenuItem.objects.find_item(name), price, 0).ok
        for i, s in enumerate(DEMO_STAFF, start=1):
            result = admin.add_employee(s["name"], f"0190000000{i}", f"staff{i}@example.com", "Chattogram",
                                        s["age"], s["designation"], s["salary"])
            assert result.ok, result.message
        customers = [services.open_customer(c["name"], customer_email(i), c["phone"], c["address"], DEMO_PASSWORD)
                     for i, c in enumerate(DEMO_CUSTOMERS, start=1)]

        find = MenuItem.objects.find_item
        # Customer 1: one paid order.
        a = customers[0]
        assert a.add_to_cart(find("Kacchi Biryani"), 2).ok
        assert a.add_to_cart(find("Borhani"), 2).ok
        result, _ = a.pay_bill()
        assert result.ok, result.message
        # Customer 2: a cart waiting to be paid.
        b = customers[1]
        assert b.add_to_cart(find("Pizza"), 1).ok
        assert b.add_to_cart(find("Mango Lassi"), 2).ok
