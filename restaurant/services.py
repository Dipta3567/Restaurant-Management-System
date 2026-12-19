"""
Opening accounts and signing in. Used by the views and by the seed_demo command.

Python had no accounts: main.py asked for a name, email, phone and address, made
a new Admin(...) or Customer(...) object, and let you straight in.
"""

import time

from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.db import IntegrityError
from django.db import transaction as db

from .models import Customer, RestaurantAdmin

User = get_user_model()


class EmailTaken(Exception):
    """The email already has an account. The forms check this first, but two
    sign-ups with the same email at the same moment (a double click on the
    button) can both pass that check; the database's unique username stops the
    second one, and this turns that error into a message instead of a crash."""

MAX_TRIES = 3       # wrong passwords before the form waits
LOCK_SECONDS = 30

# role -> the name of the profile on Django's User row (user.restaurantadmin, user.customer)
ROLE_ATTR = {"admin": "restaurantadmin", "customer": "customer"}


def _new_user(email, name, password):
    """Django's User row. The username is the email in lower case, so an email can
    only be used once. set_password() keeps only a salted hash, never the password."""
    user = User(username=email, email=email, first_name=name[:150])
    user.set_password(password)
    try:
        with db.atomic():   # a savepoint, so the outer transaction can carry on
            user.save()
    except IntegrityError:
        raise EmailTaken(email) from None
    return user


@db.atomic
def open_admin(name, email, phone, address, password):
    """Python: Admin(name=..., email=..., phone=..., address=...) in Admin_interface()."""
    user = _new_user(email, name, password)
    return RestaurantAdmin.objects.create(user=user, name=name, phone=phone, address=address)


@db.atomic
def open_customer(name, email, phone, address, password):
    """Python: Customer(name=..., email=..., phone=..., address=...) in customer_interface()."""
    user = _new_user(email, name, password)
    return Customer.objects.create(user=user, name=name, phone=phone, address=address)


def profile(user, role):
    """The RestaurantAdmin or Customer row of a signed-in user, or None."""
    if user is None or not user.is_authenticated:
        return None
    return getattr(user, ROLE_ATTR[role], None)


# ----- Signing in, with a short wait after 3 wrong tries ---------------------------

def _key(role, email):
    return f"restaurant-signin:{role}:{email}"


def sign_in(role, email, password):
    """role is "admin" or "customer". Returns (person, error)."""
    key = _key(role, email)
    state = cache.get(key) or {"tries": 0, "locked_until": 0}
    now = time.time()
    if state["locked_until"] > now:
        wait = int(state["locked_until"] - now + 0.999)
        return None, f"Too many wrong tries. Please wait {wait} seconds and try again."
    if state["locked_until"]:
        state = {"tries": 0, "locked_until": 0}

    user = authenticate(username=email, password=password) if email and password else None
    person = profile(user, role)
    if person is not None:
        cache.delete(key)
        return person, None

    state["tries"] += 1
    if state["tries"] >= MAX_TRIES:
        state["locked_until"] = now + LOCK_SECONDS
        cache.set(key, state, LOCK_SECONDS + 5)
        return None, f"Too many wrong tries. Please wait {LOCK_SECONDS} seconds and try again."
    cache.set(key, state, 15 * 60)
    left = MAX_TRIES - state["tries"]
    word = "an admin" if role == "admin" else "a customer"
    return None, (f"Wrong email or password for {word} account. "
                  f"{left} {'try' if left == 1 else 'tries'} left before a short wait.")
