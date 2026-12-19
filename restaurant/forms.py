"""
Forms: they read what was typed, check it, and give clean values to the views.

In the Python program this was int(input(...)) in main.py. A typo there (a letter,
12.45, 1,000, or just Enter) crashed the program and lost everything; here a bad
value just shows a message under the box.
"""

import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from .models import MAX_AGE, MAX_PRICE, MAX_SALARY, MAX_STOCK, MIN_AGE, NAME_MAX, Employee, clean_name

User = get_user_model()

EMAIL_TAKEN = "This email already has an account. Sign in instead, or use another email."


def normalise_email(value):
    """'  Admin@Example.COM ' -> 'admin@example.com'."""
    return (value or "").strip().lower()


def check_email(value):
    email = normalise_email(value)
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise forms.ValidationError("Enter a full email address, like name@example.com.")
    return email


def check_phone(value):
    phone = clean_name(value)
    if not re.fullmatch(r"\+?[\d\s-]+", phone):
        raise forms.ValidationError("Use digits only, with an optional + at the start.")
    digits = len(re.sub(r"\D", "", phone))
    if digits < 6 or digits > 15:
        raise forms.ValidationError("A phone number has 6 to 15 digits.")
    return phone


class WholeNumberField(forms.CharField):
    """A whole number, commas and spaces allowed: '1,500' -> 1500."""

    def __init__(self, low=1, high=MAX_PRICE, what="number", placeholder="", **kwargs):
        self.low, self.high, self.what = low, high, what
        kwargs.setdefault("max_length", 12)
        kwargs.setdefault("widget", forms.TextInput(attrs={
            "inputmode": "numeric", "autocomplete": "off", "placeholder": placeholder}))
        super().__init__(**kwargs)
        self.error_messages["required"] = f"Enter the {what}."

    def clean(self, value):
        text = re.sub(r"[,\s]", "", super().clean(value) or "")
        if re.fullmatch(r"-\d+", text):
            raise forms.ValidationError(f"The {self.what} can't be below {self.low}.")
        if re.fullmatch(r"\d*\.\d+", text):
            raise forms.ValidationError(f"Use a whole number for the {self.what}, like 5.")
        if not re.fullmatch(r"\d+", text):
            raise forms.ValidationError(f"Enter the {self.what} as a number.")
        n = int(text)
        if n < self.low:
            raise forms.ValidationError(f"The {self.what} must be at least {self.low}.")
        if n > self.high:
            raise forms.ValidationError(f"The {self.what} can be at most {self.high:,}.")
        return n


def price_field():
    return WholeNumberField(1, MAX_PRICE, "price", "e.g. 250", label="Price (Tk)")


def stock_field(low=1):
    return WholeNumberField(low, MAX_STOCK, "quantity", "e.g. 20", label="Plates ready")


def cart_quantity_field():
    return WholeNumberField(1, MAX_STOCK, "quantity", "1", label="Quantity", initial="1")


# ----- Sign in ---------------------------------------------------------------------

class SignInForm(forms.Form):
    email = forms.CharField(label="Email", max_length=100,
                            widget=forms.EmailInput(attrs={"autocomplete": "username", "autofocus": True}))
    password = forms.CharField(label="Password", max_length=128, strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def clean_email(self):
        return normalise_email(self.cleaned_data["email"])


# ----- Opening an account (customers, and admins) ----------------------------------

class PersonForm(forms.Form):
    """Python asked: name, email, phone, address, and nothing else (no password)."""

    name = forms.CharField(label="Full name", max_length=60)
    email = forms.CharField(label="Email", max_length=100, widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    phone = forms.CharField(label="Phone", max_length=20,
                            widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}))
    address = forms.CharField(label="Address", max_length=120)
    password1 = forms.CharField(label="Password", strip=False, max_length=128,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="At least 8 characters, not only numbers, and not a common password.")
    password2 = forms.CharField(label="Type the password again", strip=False, max_length=128,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_name(self):
        name = clean_name(self.cleaned_data["name"])
        if not name:
            raise forms.ValidationError("Enter a name.")
        return name

    def clean_email(self):
        email = check_email(self.cleaned_data["email"])
        if User.objects.filter(username=email).exists():
            raise forms.ValidationError(EMAIL_TAKEN)
        return email

    def clean_phone(self):
        return check_phone(self.cleaned_data["phone"])

    def clean_address(self):
        address = clean_name(self.cleaned_data["address"])
        if not address:
            raise forms.ValidationError("Enter an address.")
        return address

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords are different. Type the same one twice.")
        elif p1:
            temp_user = User(username=data.get("email") or "", email=data.get("email") or "",
                             first_name=data.get("name") or "")
            try:
                validate_password(p1, temp_user)
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return data


# ----- Admin: menu ------------------------------------------------------------------

class MenuItemForm(forms.Form):
    """Python: admin menu 1: "Enter Item Name", "Enter Item Price", "Input Item Quantity"."""
    name = forms.CharField(label="Item name", max_length=NAME_MAX,
                           widget=forms.TextInput(attrs={"placeholder": "e.g. Chicken Burger"}))
    price = price_field()
    quantity = stock_field()

    def clean_name(self):
        name = clean_name(self.cleaned_data["name"])
        if not name:
            raise forms.ValidationError("Enter the item's name.")
        return name


class MenuItemEditForm(forms.Form):
    """New: change an item's price or how many are ready (0 means sold out)."""
    price = price_field()
    quantity = stock_field(low=0)


# ----- Admin: employees -------------------------------------------------------------

class EmployeeForm(forms.Form):
    """Python: admin menu 2: name, phone, email, address, age, designation, salary.
    Python kept the age as any text ("twenty" was fine) and int(input()) on the
    salary crashed on a letter but took -500."""

    name = forms.CharField(label="Full name", max_length=60)
    designation = forms.CharField(label="Designation", max_length=40,
                                  widget=forms.TextInput(attrs={"placeholder": "e.g. Chef, Waiter, Cashier"}))
    phone = forms.CharField(label="Phone", max_length=20, widget=forms.TextInput(attrs={"type": "tel"}))
    email = forms.CharField(label="Email", max_length=100, widget=forms.EmailInput())
    address = forms.CharField(label="Address", max_length=120)
    age = WholeNumberField(MIN_AGE, MAX_AGE, "age", "e.g. 25", label="Age")
    salary = WholeNumberField(1, MAX_SALARY, "salary", "e.g. 18,000", label="Salary (Tk a month)")

    def __init__(self, *args, employee=None, **kwargs):
        self.employee = employee
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = clean_name(self.cleaned_data["name"])
        if not name:
            raise forms.ValidationError("Enter a name.")
        return name

    def clean_designation(self):
        value = clean_name(self.cleaned_data["designation"])
        if not value:
            raise forms.ValidationError("Enter a designation, like Chef or Waiter.")
        return value

    def clean_phone(self):
        return check_phone(self.cleaned_data["phone"])

    def clean_email(self):
        email = check_email(self.cleaned_data["email"])
        same = Employee.objects.filter(email=email)
        if self.employee is not None:
            same = same.exclude(pk=self.employee.pk)
        if same.exists():
            raise forms.ValidationError("An employee with this email is already on the list.")
        return email

    def clean_address(self):
        address = clean_name(self.cleaned_data["address"])
        if not address:
            raise forms.ValidationError("Enter an address.")
        return address


# ----- Customer ----------------------------------------------------------------------

class AddToCartForm(forms.Form):
    """The Add button next to a menu item."""
    quantity = cart_quantity_field()


class AddByNameForm(forms.Form):
    """Python: customer menu 2: "Enter Item Name", "Input Item Quantity"."""
    name = forms.CharField(label="Item name", max_length=NAME_MAX,
                           widget=forms.TextInput(attrs={"placeholder": "e.g. burger"}))
    quantity = cart_quantity_field()


class PayForm(forms.Form):
    """The total the customer saw on the confirm page (hidden)."""
    expected_total = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
