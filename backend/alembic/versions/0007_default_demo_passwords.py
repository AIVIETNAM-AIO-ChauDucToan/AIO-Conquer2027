"""Set the two default demo accounts to their documented passwords."""

import sqlalchemy as sa
from alembic import op

from backend.auth.initial_accounts import initial_identity
from backend.core.enums import UserRole
from backend.core.security import hash_password_sync

revision = "0007_default_demo_passwords"
down_revision = "0006_review_import_receipts"

users = sa.table(
    "users",
    sa.column("id", sa.Integer()),
    sa.column("username", sa.String()),
    sa.column("email", sa.String()),
    sa.column("password_hash", sa.String()),
    sa.column("role", sa.Enum("user", "admin", name="user_role")),
)
sessions = sa.table("auth_sessions", sa.column("user_id", sa.Integer()))


def upgrade():
    for role, password in ((UserRole.ADMIN, "admin1234"), (UserRole.USER, "user1234")):
        identity = initial_identity(role)
        account = sa.and_(
            users.c.username == identity.username,
            users.c.email == identity.email,
            users.c.role == role.value,
        )
        op.execute(
            sessions.delete().where(sessions.c.user_id.in_(sa.select(users.c.id).where(account)))
        )
        op.execute(users.update().where(account).values(password_hash=hash_password_sync(password)))


def downgrade():
    pass  # Previous password hashes cannot be restored.
