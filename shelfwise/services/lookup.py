"""ISBN lookup against the free Open Library API. Only the ISBN is ever sent."""

import json
import urllib.error
import urllib.request

from . import isbn as isbn_rules
from .errors import ShelfwiseError

API = "https://openlibrary.org/api/books?bibkeys=ISBN:{0}&format=json&jscmd=data"
MAX_BYTES = 3_000_000
TIMEOUT = 10


def _get(url: str) -> bytes:
    if not url.startswith("https://"):
        raise ShelfwiseError("Refusing a non-HTTPS address.")
    request = urllib.request.Request(url, headers={"User-Agent": "Shelfwise/1.0"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ShelfwiseError("The server's reply was too large.")
    return data


def lookup(raw_isbn: str, fetch=_get) -> dict:
    """Return form fields (plus `cover` bytes when there is one). Safe to call off-thread."""
    code = isbn_rules.normalise(raw_isbn)
    if not code:
        raise ShelfwiseError("Type an ISBN first.")
    try:
        payload = json.loads(fetch(API.format(code)))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise ShelfwiseError("Couldn't reach Open Library. Fill the details in by hand.") from None
    record = payload.get(f"ISBN:{code}")
    if not record:
        raise ShelfwiseError("Open Library has no book with that ISBN.")
    names = lambda key: [x.get("name", "") for x in record.get(key, [])]  # noqa: E731
    year = "".join(c for c in record.get("publish_date", "")[-4:] if c.isdigit())
    result = {
        "isbn": code,
        "title": record.get("title", ""),
        "authors": ", ".join(names("authors")),
        "publisher": next(iter(names("publishers")), ""),
        "year": year if len(year) == 4 else "",
        "genre": next(iter(names("subjects")), "").split(",")[0].strip()[:60],
        "cover": None,
    }
    if url := record.get("cover", {}).get("large"):
        try:
            result["cover"] = fetch(url)
        except (urllib.error.URLError, TimeoutError, OSError, ShelfwiseError):
            pass  # a missing cover is not worth failing the lookup for
    return result
