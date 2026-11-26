"""URL-safe ASCII slugs."""

import re
import unicodedata

MAX_SLUG_LENGTH = 200
MAX_TEXT_LENGTH = 10000

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slugify(text: str, max_length: int = 60) -> str:
    """Lowercase ASCII slug of `text`, at most `max_length` chars, cut at a '-' when possible."""
    if not isinstance(text, str):
        raise TypeError("text must be str")
    if isinstance(max_length, bool) or not isinstance(max_length, int):
        raise TypeError("max_length must be int")
    if not 1 <= max_length <= MAX_SLUG_LENGTH:
        raise ValueError(f"max_length must be 1..{MAX_SLUG_LENGTH}")
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"text longer than {MAX_TEXT_LENGTH} chars")
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    slug = _NON_ALNUM.sub("-", plain.lower()).strip("-")
    if not slug:
        raise ValueError("text has no letters or digits")
    if len(slug) > max_length:
        cut = slug[:max_length]
        if slug[max_length] != "-" and "-" in cut:
            cut = cut.rsplit("-", 1)[0]
        slug = cut.strip("-")
    return slug
