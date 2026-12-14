"""ISBN-10 / ISBN-13 normalisation and checksum validation."""

from .errors import ShelfwiseError


def normalise(raw: str) -> str | None:
    """Return a 13-digit ISBN, None for blank input, or raise if the checksum is wrong."""
    text = "".join(ch for ch in str(raw or "").upper() if ch not in " -")
    if not text:
        return None
    if len(text) == 10 and text[:9].isdigit() and (text[9].isdigit() or text[9] == "X"):
        digits = [int(c) for c in text[:9]] + [10 if text[9] == "X" else int(text[9])]
        if sum(d * (10 - i) for i, d in enumerate(digits)) % 11 == 0:
            body = "978" + text[:9]
            return body + check_digit(body)
    elif len(text) == 13 and text.isdigit() and text[12] == check_digit(text[:12]):
        return text
    raise ShelfwiseError(f"'{raw}' is not a valid ISBN.")


def check_digit(body: str) -> str:
    total = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(body))
    return str((10 - total % 10) % 10)
