"""Give an admin user an authenticator-app code generator (two-factor login)."""

import base64
import io

import segno
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django_otp.plugins.otp_totp.models import TOTPDevice


class Command(BaseCommand):
    help = (
        "Add an authenticator app for a user: prints a QR code and a setup key to enter in "
        "Google Authenticator, 1Password, Authy or similar. The admin then asks for its "
        "6-digit code after the password."
    )

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument(
            "--replace",
            action="store_true",
            help="Remove the user's existing authenticators first (a lost phone).",
        )

    def handle(self, *args, username, replace, **options):
        User = get_user_model()
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist as exc:
            raise CommandError(f"No user called {username!r}. Create one first.") from exc
        existing = TOTPDevice.objects.filter(user=user)
        if existing.exists() and not replace:
            raise CommandError(
                f"{username} already has an authenticator. Use --replace to start over."
            )
        existing.delete()

        device = TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=True)
        key = base64.b32encode(device.bin_key).decode().rstrip("=")
        self.stdout.write("Scan this QR code with your authenticator app:\n")
        qr = io.StringIO()
        segno.make(device.config_url, error="m").terminal(out=qr, compact=True)
        self.stdout.write(qr.getvalue())
        self.stdout.write(
            f"\nOr enter this setup key by hand (time-based, 6 digits): {key}\n"
            "Keep it secret. Log in to the admin with your password and the app's code."
        )
