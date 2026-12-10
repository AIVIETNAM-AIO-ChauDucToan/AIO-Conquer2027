"""Create the configured user unless the username or email is already taken."""

from backend.auth.initial_accounts import remove_initial_account, seed_initial_account
from backend.core.enums import UserRole

revision = "0003_seed_default_user"
down_revision = "0002_seed_default_admin"


def upgrade():
    seed_initial_account(UserRole.USER)


def downgrade():
    remove_initial_account(UserRole.USER)
