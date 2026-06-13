"""Authenticated encryption for OAuth tokens at rest (FR-2, NFR-3).

The Python standard library ships no AES, and this project is deliberately
dependency-free, so we build an authenticated stream cipher from primitives that
*are* in the stdlib (hmac + hashlib):

  * key derivation  : HKDF-SHA256 (RFC 5869) from the master key + per-record salt
  * confidentiality : HMAC-SHA256 keystream in counter mode, XORed with plaintext
  * integrity       : Encrypt-then-MAC with a separate HMAC-SHA256 key

This is the standard, well-understood construction you fall back to without a
real AEAD; it provides confidentiality and tamper-detection equivalent in spirit
to AES-GCM. If you add the `cryptography` package later, swap `encrypt`/`decrypt`
for AES-GCM without touching callers.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from . import config

_MAGIC = b"SB1"
_SALT_LEN = 16
_NONCE_LEN = 16
_MAC_LEN = 32


def _hkdf(master: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    """HKDF-SHA256 extract-and-expand."""
    prk = hmac.new(salt, master, hashlib.sha256).digest()  # extract
    out, t, counter = b"", b"", 1
    while len(out) < length:
        t = hmac.new(prk, t + info + bytes([counter]), hashlib.sha256).digest()
        out += t
        counter += 1
    return out[:length]


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(
            key, nonce + counter.to_bytes(4, "big"), hashlib.sha256
        ).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _derive(salt: bytes) -> tuple[bytes, bytes]:
    master = config.master_secret()
    enc_key = _hkdf(master, salt, b"socialbond-enc", 32)
    mac_key = _hkdf(master, salt, b"socialbond-mac", 32)
    return enc_key, mac_key


def encrypt(plaintext: str) -> str:
    """Encrypt a UTF-8 string, returning a base64 token safe to store in SQLite."""
    salt = secrets.token_bytes(_SALT_LEN)
    nonce = secrets.token_bytes(_NONCE_LEN)
    enc_key, mac_key = _derive(salt)
    data = plaintext.encode("utf-8")
    ks = _keystream(enc_key, nonce, len(data))
    ciphertext = bytes(a ^ b for a, b in zip(data, ks))
    mac = hmac.new(mac_key, _MAGIC + salt + nonce + ciphertext, hashlib.sha256).digest()
    blob = _MAGIC + salt + nonce + mac + ciphertext
    return base64.urlsafe_b64encode(blob).decode("ascii")


def decrypt(token: str) -> str:
    """Reverse of `encrypt`. Raises ValueError on tampering or bad input."""
    try:
        blob = base64.urlsafe_b64decode(token.encode("ascii"))
    except Exception as exc:  # noqa: BLE001
        raise ValueError("invalid token encoding") from exc
    if not blob.startswith(_MAGIC):
        raise ValueError("unrecognised token format")
    off = len(_MAGIC)
    salt = blob[off : off + _SALT_LEN]
    off += _SALT_LEN
    nonce = blob[off : off + _NONCE_LEN]
    off += _NONCE_LEN
    mac = blob[off : off + _MAC_LEN]
    off += _MAC_LEN
    ciphertext = blob[off:]
    enc_key, mac_key = _derive(salt)
    expected = hmac.new(
        mac_key, _MAGIC + salt + nonce + ciphertext, hashlib.sha256
    ).digest()
    if not hmac.compare_digest(mac, expected):
        raise ValueError("token authentication failed")
    ks = _keystream(enc_key, nonce, len(ciphertext))
    return bytes(a ^ b for a, b in zip(ciphertext, ks)).decode("utf-8")
