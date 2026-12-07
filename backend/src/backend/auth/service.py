from backend.auth.models import User
from backend.auth.repository import UserRepository
from backend.auth.schemas import UserPublic
from backend.core.enums import UserRole
from backend.core.repository import DuplicateRecordError
from backend.core.security import hash_password, verify_password


class UserConflict(Exception):
    pass


async def create_account(
    users: UserRepository,
    username: str,
    email: str,
    password: str,
    role: UserRole,
) -> UserPublic:
    encoded = await hash_password(password)
    try:
        record = await users.save(
            User(
                username=username,
                email=email,
                password_hash=encoded,
                role=UserRole(role).value,
            )
        )
    except DuplicateRecordError:
        raise UserConflict("Email or username already in use") from None
    return UserPublic.from_entity(record)


async def register_user(
    users: UserRepository, username: str, email: str, password: str
) -> UserPublic:
    return await create_account(users, username, email, password, UserRole.USER)


async def authenticate_user(users: UserRepository, email: str, password: str) -> UserPublic | None:
    record = await users.find_by_email(email)
    if record is None:
        local, separator, domain = email.rpartition("@")
        normalized = local + separator + domain.lower() if separator else email
        if normalized != email:
            # Registration normalizes the email domain to lowercase.
            record = await users.find_by_email(normalized)
    valid = await verify_password(password, record.password_hash if record else None)
    return UserPublic.from_entity(record) if valid and record else None
