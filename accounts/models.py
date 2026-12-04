from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """The site's user model.

    Only staff use it at launch (the admin). It exists from the first migration so that
    visitor accounts can be added later without swapping the user model.
    """
