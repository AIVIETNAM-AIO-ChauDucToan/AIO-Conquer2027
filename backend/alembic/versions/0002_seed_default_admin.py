"""Create the configured admin unless the username or email is already taken."""

from backend.auth.initial_accounts import remove_initial_account, seed_initial_account
from backend.core.enums import UserRole

revision = "0002_seed_default_admin"
down_revision = "0001_initial_schema"


def upgrade():
    seed_initial_account(UserRole.ADMIN)


def downgrade():
    remove_initial_account(UserRole.ADMIN)
