"""Argon2id password hashing with backward-compatible scrypt verification."""

import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_PASSWORD_LENGTH = 12

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_SALT_BYTES = 16

_ARGON2_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

# Used for constant-time timing protection when a login email does not exist.
DUMMY_PASSWORD_HASH: str = _ARGON2_HASHER.hash("EnterpriseOS-Dummy-Timing-Guard-2026")


def validate_password_strength(plaintext: str) -> None:
    """Validate minimum password policy (12+ characters)."""
    if not plaintext or len(plaintext) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )


def _hash_argon2(plaintext: str) -> str:
    return _ARGON2_HASHER.hash(plaintext)


def hash_password(plaintext: str) -> str:
    """Hash a new password using Argon2id with a random cryptographic salt."""
    validate_password_strength(plaintext)
    return _hash_argon2(plaintext)


def hash_initial_password() -> str:
    """Generate and hash a high-entropy initial password for admin-provisioned accounts.

    Plaintext is never returned or logged; accounts must be created with
    ``must_change_password=True``.
    """
    ephemeral_secret = secrets.token_urlsafe(32)
    return _hash_argon2(ephemeral_secret)


def hash_legacy_scrypt_for_test(plaintext: str) -> str:
    """Create a legacy scrypt hash (retained for compatibility and migration testing)."""
    salt = secrets.token_bytes(_SCRYPT_SALT_BYTES)
    derived = hashlib.scrypt(
        plaintext.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(derived).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${hash_b64}"


def _parse_scrypt_hash(
    stored_hash: str,
) -> tuple[int, int, int, bytes, bytes] | None:
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return None
    try:
        n_val = int(parts[1])
        r_val = int(parts[2])
        p_val = int(parts[3])
        salt = base64.b64decode(parts[4].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[5].encode("ascii"), validate=True)
        if n_val <= 1 or (n_val & (n_val - 1)) != 0 or r_val <= 0 or p_val <= 0 or not expected:
            return None
        return n_val, r_val, p_val, salt, expected
    except (ValueError, TypeError):
        return None


def _verify_scrypt(plaintext: str, stored_hash: str) -> bool:
    parsed = _parse_scrypt_hash(stored_hash)
    if parsed is None:
        return False
    n_val, r_val, p_val, salt, expected = parsed
    try:
        candidate = hashlib.scrypt(
            plaintext.encode("utf-8"),
            salt=salt,
            n=n_val,
            r=r_val,
            p=p_val,
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, expected)


def verify_password(plaintext: str, stored_hash: str) -> bool:
    """Verify plaintext against an Argon2id or legacy scrypt hash safely."""
    if not plaintext or not stored_hash:
        return False
    if stored_hash.startswith("$argon2id$"):
        try:
            return bool(_ARGON2_HASHER.verify(stored_hash, plaintext))
        except (VerifyMismatchError, InvalidHashError, VerificationError):
            return False
    if stored_hash.startswith("scrypt$"):
        return _verify_scrypt(plaintext, stored_hash)
    return False


def needs_rehash(stored_hash: str) -> bool:
    """Return True if a valid hash uses legacy scrypt or outdated Argon2id parameters."""
    if stored_hash.startswith("scrypt$"):
        return _parse_scrypt_hash(stored_hash) is not None
    if stored_hash.startswith("$argon2id$"):
        try:
            return bool(_ARGON2_HASHER.check_needs_rehash(stored_hash))
        except InvalidHashError:
            return False
    return False


def verify_and_upgrade_password(
    plaintext: str, stored_hash: str
) -> tuple[bool, str | None]:
    """Verify password and return an upgraded Argon2id hash only if verification succeeds."""
    if not verify_password(plaintext, stored_hash):
        return False, None
    if needs_rehash(stored_hash):
        return True, _hash_argon2(plaintext)
    return True, None


def verify_dummy_password(plaintext: str) -> None:
    """Execute constant-time dummy Argon2id verification for unknown-user timing parity."""
    verify_password(plaintext or "dummy-mismatch", DUMMY_PASSWORD_HASH)
