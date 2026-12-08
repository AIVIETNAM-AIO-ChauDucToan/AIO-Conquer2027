import os

import sqlalchemy as sa
from alembic import op
from pydantic import ValidationError

from backend.auth.schemas import AccountIdentity, RegisterRequest
from backend.core.enums import UserRole
from backend.core.security import hash_password_sync

role_type = sa.Enum("user", "admin", name="user_role")
users = sa.table(
    "users",
    sa.column("username", sa.String()),
    sa.column("email", sa.String()),
    sa.column("password_hash", sa.String()),
    sa.column("role", role_type),
)


def initial_identity(role: UserRole) -> AccountIdentity:
    prefix = f"DEFAULT_{role.name}"
    try:
        return AccountIdentity(
            username=os.getenv(f"{prefix}_USERNAME", role.value),
            email=os.getenv(f"{prefix}_EMAIL", f"{role.value}@example.com"),
        )
    except ValidationError as exc:
        fields = ", ".join(str(error["loc"][0]) for error in exc.errors(include_input=False))
        raise ValueError(f"Invalid default {role.value} configuration for {fields}") from None


def seed_initial_account(role: UserRole) -> None:
    identity = initial_identity(role)
    existing = (
        sa.select(1)
        .select_from(users)
        .where(sa.or_(users.c.email == identity.email, users.c.username == identity.username))
    )
    if not op.get_context().as_sql and op.get_bind().scalar(sa.select(existing.exists())):
        return

    password_variable = f"DEFAULT_{role.name}_PASSWORD"
    password = os.getenv(password_variable, "")
    if not password.strip():
        raise ValueError(f"Set {password_variable} to create the default {role.value} account")
    try:
        account = RegisterRequest(**identity.model_dump(), password=password)
    except ValidationError:
        raise ValueError(f"{password_variable} must be 8–256 characters") from None

    # The conditional INSERT also runs in offline migration scripts.
    values = sa.select(
        sa.literal(account.username),
        sa.literal(account.email),
        sa.literal(hash_password_sync(account.password.get_secret_value())),
        sa.literal(role.value, type_=role_type),
    ).where(~existing.exists())
    op.execute(users.insert().from_select(["username", "email", "password_hash", "role"], values))


def remove_initial_account(role: UserRole) -> None:
    identity = initial_identity(role)
    op.execute(users.delete().where(users.c.email == identity.email, users.c.role == role.value))
