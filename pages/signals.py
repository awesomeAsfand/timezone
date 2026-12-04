from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .cache import bump_pages_version
from .models import Page


@receiver(post_save, sender=Page)
@receiver(post_delete, sender=Page)
def page_changed(sender, **kwargs):
    # Every page's links depend on which pages are published.
    bump_pages_version()
