"""RFC 9562-compatible UUIDv7 generator for primary keys."""

import secrets
import time
import uuid


def uuid7() -> uuid.UUID:
    """Generate a time-ordered UUIDv7 using 48-bit millisecond Unix epoch."""
    unix_ms = time.time_ns() // 1_000_000
    rand_bytes = secrets.token_bytes(10)

    # First 48 bits: Unix timestamp in milliseconds
    time_high = (unix_ms >> 16) & 0xFFFFFFFF
    time_low = unix_ms & 0xFFFF

    # 4-bit version (0111 = 7) + 12-bit rand_a
    rand_a = int.from_bytes(rand_bytes[0:2], "big") & 0x0FFF
    ver_rand_a = (0x7 << 12) | rand_a

    # 2-bit variant (10) + 62-bit rand_b
    rand_b = int.from_bytes(rand_bytes[2:10], "big") & ((1 << 62) - 1)
    var_rand_b = (0b10 << 62) | rand_b

    value = (time_high << 96) | (time_low << 80) | (ver_rand_a << 64) | var_rand_b
    return uuid.UUID(int=value)
