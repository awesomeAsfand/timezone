"""Text helpers shared by slugs and search: accent removal and slug building."""

import re
import unicodedata

# Letters that Unicode does not decompose into a base letter plus an accent.
_SPECIAL = str.maketrans(
    {
        "ß": "ss",
        "æ": "ae",
        "Æ": "ae",
        "ø": "o",
        "Ø": "o",
        "đ": "d",
        "Đ": "d",
        "ł": "l",
        "Ł": "l",
        "ı": "i",
        "œ": "oe",
        "Œ": "oe",
        "þ": "th",
        "ð": "d",
        "ʻ": "",
        "ʼ": "",
        "’": "",
        "'": "",
    }
)


def fold(text: str) -> str:
    """Lowercase ASCII with accents removed: "São Paulo" -> "sao paulo"."""
    text = text.translate(_SPECIAL)
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", ascii_only).strip().lower()


def slugify(text: str) -> str:
    """URL slug: lowercase ASCII words joined by hyphens: "St. John's" -> "st-johns"."""
    return re.sub(r"[^a-z0-9]+", "-", fold(text)).strip("-")


def normalize_query(text: str) -> str:
    """Search input folded the same way as the stored search text."""
    return re.sub(r"[^a-z0-9]+", " ", fold(text)).strip()
