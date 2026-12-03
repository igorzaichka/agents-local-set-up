"""Slugs for many texts at once."""

from collections.abc import Sequence

from slugkit.slug import slugify

MAX_BATCH_SIZE = 1000


def slugify_many(texts: Sequence[str], max_length: int = 60) -> list[str]:
    """Slug of every text, in order, or the first error with the item's index (all or nothing)."""
    if not isinstance(texts, (list, tuple)):
        raise TypeError("texts must be a list or tuple of str")
    if len(texts) > MAX_BATCH_SIZE:
        raise ValueError(f"more than {MAX_BATCH_SIZE} texts")
    slugs = []
    for i, text in enumerate(texts):
        try:
            slugs.append(slugify(text, max_length))
        except (TypeError, ValueError) as e:
            raise type(e)(f"item {i}: {e}") from e
    return slugs
