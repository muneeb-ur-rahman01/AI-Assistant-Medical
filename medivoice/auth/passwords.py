"""Password hashing (scrypt, memory-hard) and password policy. Standard library only."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re

_N, _R, _P, _DKLEN = 2 ** 14, 8, 1, 32
MIN_LENGTH = 10
MAX_LENGTH = 128
_COMMON = {
    "password", "password1", "password123", "123456789", "1234567890", "qwerty123", "iloveyou1", "admin12345",
    "welcome123", "letmein123", "pakistan123", "medivoice1", "abc1234567", "passw0rd12",
}


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN, maxmem=64 * 2 ** 20)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, expected = stored.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                            dklen=len(base64.b64decode(expected)), maxmem=64 * 2 ** 20)
        return hmac.compare_digest(dk, base64.b64decode(expected))
    except (ValueError, TypeError):
        return False


# Verifying against this when the account does not exist keeps response time constant (no user enumeration).
DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


def password_problems(password: str, email: str = "", name: str = "") -> list[str]:
    problems = []
    if len(password) < MIN_LENGTH:
        problems.append(f"Use at least {MIN_LENGTH} characters.")
    if len(password) > MAX_LENGTH:
        problems.append(f"Use at most {MAX_LENGTH} characters.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        problems.append("Include both letters and numbers.")
    low = password.lower()
    if low in _COMMON:
        problems.append("This password is too common.")
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in low:
        problems.append("Do not include your email address in the password.")
    for part in name.lower().split():
        if len(part) >= 4 and part in low:
            problems.append("Do not include your name in the password.")
            break
    return problems
