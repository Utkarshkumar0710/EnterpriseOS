"""Opaque refresh token generation and SHA-256 hashing helpers."""

import hashlib
import hmac
import secrets


def generate_refresh_token() -> str:
    """Generate a cryptographically random 256-bit opaque refresh token."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """Hash a refresh token with SHA-256 hex digest before database lookup/storage."""
    if not token:
        raise ValueError("Refresh token must not be empty.")
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_hash_equals(expected_hash: str, candidate_hash: str) -> bool:
    """Compare two hex digests in constant time."""
    return hmac.compare_digest(expected_hash, candidate_hash)
