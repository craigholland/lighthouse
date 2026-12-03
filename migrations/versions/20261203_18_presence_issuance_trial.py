"""Bound disposable G1 trial issuance without resetting existing charges."""

from alembic import op

revision = "20261203_18"
down_revision = "20261203_17"
branch_labels = None
depends_on = None


def _replace_window(limit: int) -> None:
    """Replace only the cardinality check, preserving existing timestamps."""
    name = op.f("ck_runtime_presence_admission_window")
    op.drop_constraint(name, "runtime_presence_admission", schema="public", type_="check")
    op.create_check_constraint(
        name, "runtime_presence_admission",
        f"cardinality(accepted) <= {limit} AND array_position(accepted, NULL) IS NULL",
        schema="public",
    )


def upgrade() -> None:
    """Allow the candidate limit without mutating window data."""
    _replace_window(750)


def downgrade() -> None:
    """Restore the baseline check, failing if the retained data exceeds it."""
    _replace_window(600)
