"""Word helpers."""

MAX_TEXT_CHARS = 100000


def truncate_words(text: str, limit: int) -> str:
    """First `limit` words of `text`, single-spaced."""
    if not isinstance(text, str):
        raise TypeError("text must be str")
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise TypeError("limit must be int")
    if limit < 0:
        raise ValueError("limit must be >= 0")
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError(f"text longer than {MAX_TEXT_CHARS} chars")
    return " ".join(text.split()[:limit])
