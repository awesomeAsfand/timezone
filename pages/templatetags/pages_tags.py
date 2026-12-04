import json

from django import template
from django.utils.safestring import mark_safe

register = template.Library()

_ESCAPES = {ord("<"): "\u003c", ord(">"): "\u003e", ord("&"): "\u0026"}


@register.filter
def ld_json(value) -> str:
    """Structured data, safe inside <script type="application/ld+json">."""
    return mark_safe(json.dumps(value, ensure_ascii=False).translate(_ESCAPES))
