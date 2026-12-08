from django.conf import settings
from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.admin import UserAdmin
from django_otp.admin import OTPAdminAuthenticationForm

from .models import User


class TwoFactorAdminSite(admin.AdminSite):
    """The admin, asking for an authenticator code after the password when
    settings.ADMIN_REQUIRE_2FA is on (production). A user without a confirmed device
    cannot get in; add one with `python manage.py add_totp <username>`."""

    @property
    def login_form(self):
        return OTPAdminAuthenticationForm if settings.ADMIN_REQUIRE_2FA else AdminAuthenticationForm

    @property
    def login_template(self):
        return "otp/admin111/login.html" if settings.ADMIN_REQUIRE_2FA else None

    def has_permission(self, request):
        allowed = super().has_permission(request)
        if settings.ADMIN_REQUIRE_2FA:
            return allowed and request.user.is_verified()
        return allowed


# django-otp's documented way to change the default site: keep the instance (its name and
# every registration stay), swap its class.
admin.site.__class__ = TwoFactorAdminSite

admin.site.register(User, UserAdmin)
