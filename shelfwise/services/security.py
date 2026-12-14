"""Password hashing (scrypt) and input rules shared by every form."""

import base64
import hashlib
import hmac
import os
import re
import secrets

from .errors import ShelfwiseError

_N, _R, _P = 2**14, 8, 1
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,40}$")
MIN_PASSWORD = 8


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32)


def _encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = _derive(password, salt, _N, _R, _P)
    return f"scrypt${_N}${_R}${_P}${_encode(salt)}${_encode(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        actual = _derive(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(actual, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


def check_username(username: str) -> str:
    username = username.strip()
    if not USERNAME_RE.match(username):
        raise ShelfwiseError("Username: 3-40 letters, digits, dot, dash or underscore.")
    return username


def check_password(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise ShelfwiseError(f"Password must be at least {MIN_PASSWORD} characters.")
    if len(password) > 128:
        raise ShelfwiseError("Password must be at most 128 characters.")
    return password


def temporary_password() -> str:
    return secrets.token_urlsafe(9)
