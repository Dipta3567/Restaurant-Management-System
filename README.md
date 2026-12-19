# Restaurant Management System

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white) ![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white) ![MySQL](https://img.shields.io/badge/MySQL-8-4479A1?logo=mysql&logoColor=white) ![SQLite](https://img.shields.io/badge/SQLite-supported-003B57?logo=sqlite&logoColor=white) ![Tests](https://img.shields.io/badge/tests-52%20passing-brightgreen) ![License](https://img.shields.io/badge/license-MIT-blue)

A Django web app for running a small restaurant: admins manage the menu, stock, staff and orders, and customers order food and pay the bill.

The project is a web version of an earlier menu-driven Python console program. It keeps that program's features, adds accounts, stored data and an order history, and fixes several bugs from the original. It is a practice project: no real food or money is involved, and it is set up to run on a local machine, not on a public server.

## Screenshots

> This app is not hosted online. You can run it on your own computer in a few minutes with the [Quick start](#quick-start-sqlite) below; the demo data used in these screenshots comes with it.

| Home page with how it works and the demo accounts | Customer: the menu (sold-out dishes are marked) |
| --- | --- |
| <img src="docs/screenshots/home.png" alt="Home page with how it works and the demo accounts"> | <img src="docs/screenshots/customer-menu.png" alt="Customer: the menu (sold-out dishes are marked)"> |

| Customer: the cart and the bill | Customer: order history |
| --- | --- |
| <img src="docs/screenshots/customer-cart.png" alt="Customer: the cart and the bill"> | <img src="docs/screenshots/customer-orders.png" alt="Customer: order history"> |

| Admin: menu, prices and plates ready | Admin: employees and monthly salaries |
| --- | --- |
| <img src="docs/screenshots/admin-menu.png" alt="Admin: menu, prices and plates ready"> | <img src="docs/screenshots/admin-employees.png" alt="Admin: employees and monthly salaries"> |

| Admin: paid orders |   |
| --- | --- |
| <img src="docs/screenshots/admin-orders.png" alt="Admin: paid orders"> |   |

## Quick start (SQLite)

The fastest way to try the app, without installing MySQL. For the full MySQL setup, see [Getting started](#getting-started).

```bash
git clone https://github.com/Dipta3567/Restaurant-Management-System.git
cd Restaurant-Management-System
python -m venv venv
venv\Scripts\activate            # macOS / Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # macOS / Linux: cp .env.example .env
```

Open `.env` and uncomment the line `DB_ENGINE=sqlite`. Then:

```bash
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open <http://127.0.0.1:8000>. Sign in as admin `admin@example.com` or customer `customer1@example.com`, password `demo1234`.

---

## Features

**Admins**

- Sign in with an email and password. The very first admin is created from a one-time setup page; after that, only a signed-in admin can add more admins.
- Add dishes with a name, price and number of plates ready. Change the price or stock (0 marks a dish as sold out), or delete a dish after a confirmation page.
- Keep an employee list with designation, age, salary and contact details, plus the monthly salary total. Employees can be edited or removed.
- See today's sales, all-time sales and every paid order.

**Customers**

- Sign up or sign in. The cart is saved with the account, so it is still there at the next sign-in.
- Browse and search the menu. Sold-out dishes are marked and can't be added.
- Add dishes with an **Add** button, or by typing the dish name (case-insensitive).
- View the cart and its total, remove dishes, and pay on a confirmation page that shows the whole bill.
- See past orders.

**Business rules**

- A customer can't put more of a dish in the cart than the kitchen has ready, counting what is already in the cart.
- Stock goes down when the bill is paid, not when a dish is added. Paying checks the stock again.
- If the bill total changes after the confirmation page was opened (because a price or the cart changed), the payment is stopped and the customer sees the new total.
- Each dish name can be on the menu only once. Deleting a dish removes it from every cart, while paid orders keep their own copy of the name and price.

**Security**

- Passwords are stored as salted PBKDF2 hashes, and Django's password rules apply.
- After 3 wrong passwords for an account, sign-in is paused for 30 seconds.
- Every form has CSRF protection, and templates escape HTML.
- Payments and stock changes run in database transactions with row locks, so two customers can't both buy the last plate.

**Tooling**

- A `seed_demo` management command loads made-up demo data, or resets or empties the database.
- Django's built-in admin site is available at `/django-admin/` for inspecting the tables.

## Tech stack

| Part | Choice |
| --- | --- |
| Language | Python 3.10 or newer |
| Web framework | Django 5.2 |
| Database | MySQL 8 by default, or SQLite for a quick local setup |
| MySQL driver | PyMySQL (pure Python, so it needs no C compiler) |
| Configuration | python-dotenv and a `.env` file |
| Front end | Django templates and plain CSS, with no JavaScript |

## Getting started

### Prerequisites

- **Python 3.10 or newer.** Check with `py --version` on Windows or `python3 --version` on macOS/Linux.
- **MySQL 8** (optional). Skip it to use SQLite instead; see [Using SQLite instead of MySQL](#using-sqlite-instead-of-mysql).

### 1. Clone the repository

```bash
git clone https://github.com/Dipta3567/Restaurant-Management-System.git
cd Restaurant-Management-System
```

### 2. Create a virtual environment and install the dependencies

**Windows (PowerShell)**

```powershell
py -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

If PowerShell reports that running scripts is disabled, use Command Prompt and run `venv\Scripts\activate.bat` instead.

**macOS / Linux**

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Create the database (MySQL only)

Sign in to MySQL as an administrative user (for example with the MySQL command-line client or MySQL Workbench) and run the following, replacing `choose-a-password`:

```sql
CREATE DATABASE restaurant CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'restaurant_user'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT ALL PRIVILEGES ON restaurant.* TO 'restaurant_user'@'localhost';
GRANT ALL PRIVILEGES ON test_restaurant.* TO 'restaurant_user'@'localhost';
```

The last line allows Django to create the temporary `test_restaurant` database that the test suite uses. Its name is always `test_` followed by the main database name.

MariaDB has not been tested. If you use it, note that Django 5.2 requires MariaDB 10.5 or newer, and some older XAMPP bundles ship 10.4.

### 4. Configure the environment

Copy the example settings file:

```powershell
copy .env.example .env        # Windows
```

```bash
cp .env.example .env          # macOS / Linux
```

Then edit `.env`. At minimum, set `DB_PASSWORD` (for MySQL) and `DJANGO_SECRET_KEY`. To generate a secret key:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

`.env` is listed in `.gitignore`, so it stays out of version control. All settings are described under [Configuration](#configuration).

### 5. Create the tables

```bash
python manage.py migrate
```

### 6. Load demo data (optional)

```bash
python manage.py seed_demo
```

This creates the following made-up accounts:

| Role | Email | Password |
| --- | --- | --- |
| Admin | `admin@example.com` | `demo1234` |
| Customers | `customer1@example.com`, `customer2@example.com` | `demo1234` |

It also adds a menu of nine dishes (one sold out), four employees, a paid order for the first customer and a waiting cart for the second.

- `python manage.py seed_demo --reset` deletes all restaurant data and loads the demo again.
- `python manage.py seed_demo --empty` deletes all restaurant data and leaves the database empty.

Both ask for confirmation; add `--yes` to skip the question. Superusers created with `createsuperuser` are never deleted.

To start without demo data, skip this step. The first visit to the **Admin panel** offers to create the first admin account.

## Usage

Start the development server:

```bash
python manage.py runserver
```

Then open <http://127.0.0.1:8000>. Press `Ctrl+C` to stop the server.

- **Home** offers the **Admin panel** and the **Customer panel**.
- **Admin panel**: a summary card (today's sales, menu size, employees, all-time sales) and tabs for **Menu**, **Add an item**, **Employees**, **Add an employee**, **Orders** and **Admins**.
- **Customer panel**: **Sign in** or **Create an account**, then tabs for **Menu**, **Cart** and **My orders**. **Pay the bill** opens a confirmation page.
- **Sign out** is in the page header.

To try a full order, use two browser windows (for example, one private): sign in as the admin in one and as a customer in the other.

### Django admin site

To inspect the database tables, create a superuser and open <http://127.0.0.1:8000/django-admin/>:

```bash
python manage.py createsuperuser
```

This developer tool is separate from the restaurant's own Admin panel.

## Configuration

Settings are read from `.env` in the project root, or from environment variables with the same names (environment variables take precedence).

| Variable | Default | Description |
| --- | --- | --- |
| `DJANGO_DEBUG` | `0` | `1` enables debug pages and lets `runserver` serve the CSS. Use `1` for local development. |
| `DJANGO_SECRET_KEY` | none | Required when `DJANGO_DEBUG` is off. With debug on, an insecure development key is used if this is empty. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated host names the site may be served under. |
| `DB_ENGINE` | `mysql` | Set to `sqlite` to use a local `db.sqlite3` file instead of MySQL. |
| `DB_NAME` | `restaurant` | MySQL database name. |
| `DB_USER` | `restaurant_user` | MySQL user. |
| `DB_PASSWORD` | empty | MySQL password. |
| `DB_HOST` | `127.0.0.1` | MySQL host. |
| `DB_PORT` | `3306` | MySQL port. |
| `DJANGO_TIME_ZONE` | `Asia/Dhaka` | Time zone used for timestamps and "today's sales". |
| `RESTAURANT_NAME` | `Mamar Restaurant` | Name shown on every page. |

### Using SQLite instead of MySQL

Add this line to `.env`:

```
DB_ENGINE=sqlite
```

Django then stores everything in `db.sqlite3` in the project root (ignored by Git). Remove the line to switch back to MySQL.

### Limits and conventions

- Prices are whole Taka from 1 to 1,00,000 Tk per dish, and amounts are shown with Bangladeshi digit grouping (for example `1,23,456 Tk`).
- Up to 10,000 plates of one dish can be in stock.
- Salaries are 1 to 10,00,000 Tk a month, and employee ages are 16 to 100.
- One email address belongs to one account, admin or customer, and letter case is ignored.
- Sessions end when the browser closes or after 30 minutes of inactivity.
- The sign-in pause is kept in the server's memory, so restarting the server clears it.
- There is no real payment: **Pay** records the order and updates the stock.

## Running the tests

```bash
python manage.py test
```

The suite has 52 tests. Django creates a temporary test database, runs the tests in it and deletes it, so existing data is not touched. When MySQL is used, the database user needs the `test_restaurant` grant from [step 3](#3-create-the-database-mysql-only).

The tests cover:

- **Behaviour compared with the original console program.** `restaurant/test_data/original-python-outputs.json` records the menu, employees, cart, total and printed output after each step of 12 scenarios run on the original Python classes. The tests replay each scenario against the web app and require the same result, except at steps where the original was wrong; there, the `FIXED` table in `restaurant/tests.py` states the intended difference.
- **Business rules**: input validation, duplicate dishes and emails, password hashing, stock checks, payments, price and cart changes before paying, order history, deleting dishes, employee management, and duplicate submissions.
- **Pages**, using Django's test client: sign-up and sign-in, the first-admin page, cart and payment, admin pages, role separation, the sign-in pause, CSRF enforcement and HTML escaping.
- **The `seed_demo` command**, including `--reset` and `--empty`.

The full suite has been run on Windows 11 with Python 3.14 and SQLite, where all 52 tests pass. Other platforms and the MySQL backend were not covered by that run.

## Project structure

```
restaurant-management/
├── manage.py                     Django command-line entry point
├── requirements.txt              Python dependencies
├── .env.example                  Example settings; copy to .env
├── config/
│   ├── settings.py               Settings, read from .env
│   ├── urls.py                   Root URLs (restaurant app and /django-admin/)
│   ├── wsgi.py
│   └── asgi.py
└── restaurant/                   The application
    ├── models.py                 Tables and business rules (menu, stock, cart, payment, employees)
    ├── views.py                  One function per page
    ├── forms.py                  Input parsing and validation
    ├── services.py               Account creation and sign-in with the retry pause
    ├── urls.py                   App URLs
    ├── admin.py                  Django admin site registration
    ├── context_processors.py     Values available to every template
    ├── templatetags/             The |tk currency filter
    ├── templates/restaurant/     HTML templates (base.html is the shared layout)
    ├── static/restaurant/        Stylesheet
    ├── migrations/               Database migrations
    ├── management/commands/      The seed_demo command
    ├── tests.py                  Test suite
    └── test_data/                Recorded output of the original console program
```

## Troubleshooting

| Message or symptom | Likely cause and fix |
| --- | --- |
| `Access denied for user 'restaurant_user'` | `DB_PASSWORD` in `.env` doesn't match the MySQL user, or the `CREATE USER` step wasn't run. |
| `Can't connect to MySQL server on '127.0.0.1'` | MySQL isn't running. On Windows, start the **MySQL80** service from **Services**; on macOS/Linux, start it with your service manager (for example `brew services start mysql` or `sudo systemctl start mysql`). |
| `Unknown database 'restaurant'` | Run the `CREATE DATABASE` statement from step 3. |
| `Set DJANGO_SECRET_KEY in your .env file` | `.env` is missing, or it has no `DJANGO_SECRET_KEY` while `DJANGO_DEBUG` is off. |
| `'cryptography' package is required` | Run `pip install -r requirements.txt` again inside the virtual environment. |
| `No module named 'django'` | The virtual environment isn't active. Activate it as shown in step 2. |
| Pages have no styling | `runserver` only serves static files when `DJANGO_DEBUG=1`. |
| `seed_demo` says the restaurant already has data | Use `--reset` to replace the existing data with the demo. |

## Deployment note

The project is configured for local development. Running it on a public server would need additional work that is not covered here: `DJANGO_DEBUG=0`, a strong secret key, HTTPS with secure cookie settings, a production web server and static file hosting. Also note that the home page shows the demo credentials whenever the demo admin account exists.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
