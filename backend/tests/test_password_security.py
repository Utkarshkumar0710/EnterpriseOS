"""Tests for Sub-Milestone 2.3.2.1 — Argon2id and legacy scrypt password security."""

import pytest
from app.security.passwords import (
    MIN_PASSWORD_LENGTH,
    hash_initial_password,
    hash_legacy_scrypt_for_test,
    hash_password,
    needs_rehash,
    verify_and_upgrade_password,
    verify_dummy_password,
    verify_password,
)
from argon2 import PasswordHasher, Type


def test_argon2id_hash_and_verify() -> None:
    """Hash new passwords with Argon2id, random salt, and verify correctly."""
    pw = "Correct-Horse-Battery-Staple-2026"
    h1 = hash_password(pw)
    h2 = hash_password(pw)

    assert h1.startswith("$argon2id$")
    assert h1 != h2
    assert pw not in h1
    assert verify_password(pw, h1) is True
    assert verify_password("Wrong-Password-2026", h1) is False
    assert needs_rehash(h1) is False


def test_initial_password_and_minimum_length() -> None:
    """Enforce 12-character minimum for new passwords and safe initial hashing."""
    with pytest.raises(ValueError, match=str(MIN_PASSWORD_LENGTH)):
        hash_password("short-pw")

    init_hash = hash_initial_password()
    assert init_hash.startswith("$argon2id$")


def test_legacy_scrypt_compatibility_and_safe_upgrade() -> None:
    """Existing scrypt hashes verify and upgrade to Argon2id only on success."""
    pw = "Legacy-Scrypt-Password-2026"
    scrypt_hash = hash_legacy_scrypt_for_test(pw)

    assert verify_password(pw, scrypt_hash) is True
    assert needs_rehash(scrypt_hash) is True

    # Failed verification must NEVER return an upgraded hash
    ok_fail, upgraded_fail = verify_and_upgrade_password("Wrong-Password-2026", scrypt_hash)
    assert ok_fail is False
    assert upgraded_fail is None

    # Successful verification returns an upgraded Argon2id hash
    ok_pass, upgraded_pass = verify_and_upgrade_password(pw, scrypt_hash)
    assert ok_pass is True
    assert upgraded_pass is not None
    assert upgraded_pass.startswith("$argon2id$")
    assert verify_password(pw, upgraded_pass) is True
    assert needs_rehash(upgraded_pass) is False


def test_outdated_argon2_params_trigger_needs_rehash() -> None:
    """Outdated Argon2id parameters are flagged for transparent rehash."""
    pw = "Outdated-Argon2-Params-2026"
    weak_hasher = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1, type=Type.ID)
    old_hash = weak_hasher.hash(pw)

    assert verify_password(pw, old_hash) is True
    assert needs_rehash(old_hash) is True

    ok, upgraded = verify_and_upgrade_password(pw, old_hash)
    assert ok is True
    assert upgraded is not None
    assert needs_rehash(upgraded) is False


@pytest.mark.parametrize(
    "bad_hash",
    [
        "",
        "not-a-hash",
        "$argon2id$corrupted",
        "$2b$12$unsupportedbcryptplaceholder",
        "scrypt$invalid$parts",
        "scrypt$0$8$1$AAAA$AAAA",
        "scrypt$16384$8$1$not-valid-base64!$also-bad!",
    ],
)
def test_malformed_and_unsupported_hashes_fail_safely(bad_hash: str) -> None:
    """Malformed or unsupported hash strings return False without raising."""
    assert verify_password("Any-Password-2026", bad_hash) is False
    assert needs_rehash(bad_hash) is False


def test_dummy_verification_executes_safely() -> None:
    """Dummy verification runs without raising for missing-user timing parity."""
    verify_dummy_password("Any-Candidate-2026")
