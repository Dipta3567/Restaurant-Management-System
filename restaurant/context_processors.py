"""Values every page (template) can use, like the restaurant's name and who is signed in."""

from django.conf import settings

from .services import profile


def restaurant_context(request):
    user = getattr(request, "user", None)
    me_admin = profile(user, "admin")
    me_customer = profile(user, "customer")
    return {
        "restaurant_name": settings.RESTAURANT_NAME,
        "me_admin": me_admin,
        "me_customer": me_customer,
        "me_person": me_admin or me_customer,
    }
