"""Word helpers."""


def truncate_words(text: str, limit: int) -> str:
    """First `limit` words of `text`, single-spaced."""
    words = text.split()
    if len(words) <= limit:
        return " ".join(words)
    return " ".join(words[: limit + 1])
