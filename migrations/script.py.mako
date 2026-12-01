"""${message}"""

from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    """Apply this explicitly invoked schema revision."""
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    """Reverse this revision only when its reviewed data-loss policy permits."""
    ${downgrades if downgrades else "pass"}
