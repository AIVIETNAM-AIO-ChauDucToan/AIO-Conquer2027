"""Create the configured user unless the username or email is already taken."""

import os

import sqlalchemy as sa
from alembic import op
from pydantic import ValidationError

from backend.auth.schemas import RegisterRequest
from backend.core.security import hash_password_sync

revision = "0003_seed_default_user"
down_revision = "0002_seed_default_admin"

role_type = sa.Enum("user", "admin", name="user_role")
users = sa.table(
    "users",
    sa.column("username", sa.String()),
    sa.column("email", sa.String()),
    sa.column("password_hash", sa.String()),
    sa.column("role", role_type),
)


def configured_account():
    try:
        return RegisterRequest(
            username=os.getenv("DEFAULT_USER_USERNAME", "user"),
            email=os.getenv("DEFAULT_USER_EMAIL", "user@example.com"),
            password=os.getenv("DEFAULT_USER_PASSWORD", "user1234"),
        )
    except ValidationError as exc:
        fields = ", ".join(str(error["loc"][0]) for error in exc.errors(include_input=False))
        raise ValueError(f"Invalid default user configuration for {fields}") from None


def upgrade():
    account = configured_account()
    existing = (
        sa.select(1)
        .select_from(users)
        .where(
            sa.or_(
                users.c.email == account.email,
                users.c.username == account.username,
            )
        )
    )
    # A conditional INSERT also works in offline migration scripts.
    values = sa.select(
        sa.literal(account.username),
        sa.literal(account.email),
        sa.literal(hash_password_sync(account.password.get_secret_value())),
        sa.literal("user", type_=role_type),
    ).where(~existing.exists())
    op.execute(users.insert().from_select(["username", "email", "password_hash", "role"], values))


def downgrade():
    account = configured_account()
    op.execute(users.delete().where(users.c.email == account.email, users.c.role == "user"))
