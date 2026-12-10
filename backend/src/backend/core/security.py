from anyio import CapacityLimiter, to_thread
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError

_hasher = PasswordHash.recommended()
_dummy_hash = _hasher.hash("unknown account")
# Limit memory-intensive Argon2 work per worker and keep it off the event loop.
_hash_slots = CapacityLimiter(2)


def hash_password_sync(password: str) -> str:
    return _hasher.hash(password)


async def hash_password(password: str) -> str:
    return await to_thread.run_sync(hash_password_sync, password, limiter=_hash_slots)


async def verify_password(password: str, encoded: str | None) -> bool:
    candidate = _dummy_hash if encoded is None else encoded
    try:
        return await to_thread.run_sync(_hasher.verify, password, candidate, limiter=_hash_slots)
    except HashVerificationError, UnknownHashError:
        return False
