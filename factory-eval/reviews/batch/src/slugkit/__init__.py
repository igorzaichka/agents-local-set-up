"""slugkit: small text helpers for URLs."""

from slugkit.batch import MAX_BATCH_SIZE, slugify_many
from slugkit.slug import MAX_SLUG_LENGTH, MAX_TEXT_LENGTH, slugify

__all__: list[str] = [
    "MAX_BATCH_SIZE",
    "MAX_SLUG_LENGTH",
    "MAX_TEXT_LENGTH",
    "slugify",
    "slugify_many",
]
