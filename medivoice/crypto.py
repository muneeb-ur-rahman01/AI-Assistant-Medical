"""Encryption at rest for PHI (transcripts, field values, audio). PRD §10."""
from __future__ import annotations

import hashlib
import logging
from functools import lru_cache

from cryptography.fernet import Fernet

from .config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def _fernet() -> Fernet:
    settings = get_settings()
    key = settings.encryption_key
    if not key:
        key_file = settings.data_dir / ".dev_encryption_key"
        if key_file.exists():
            key = key_file.read_text().strip()
        else:
            key = Fernet.generate_key().decode()
            key_file.write_text(key)
        log.warning("Using a development encryption key from %s — set MEDIVOICE_ENCRYPTION_KEY", key_file)
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_text(value: str | None) -> str | None:
    if value is None:
        return None
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_text(token: str | None) -> str | None:
    if token is None:
        return None
    return _fernet().decrypt(token.encode("ascii")).decode("utf-8")


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt_bytes(data: bytes) -> bytes:
    return _fernet().decrypt(data)


def sha256(value: str | bytes) -> str:
    if isinstance(value, str):
        value = value.encode("utf-8")
    return hashlib.sha256(value).hexdigest()
