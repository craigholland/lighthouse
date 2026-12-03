"""Store bounded A1 proof material separately from authoritative Session history."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "20261202_12"
down_revision = "20261202_11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Append per-Session finite slots, an ephemeral proof cache, and rolling charges."""
    for name in ("pending_intent", "closed_intent", "recovery_intent", "accepted_receipt"):
        op.add_column("runtime_session_presence", sa.Column(name, JSONB()), schema="public")
        op.create_check_constraint(
            op.f(f"ck_runtime_session_presence_{name}_bounds"), "runtime_session_presence",
            f"{name} IS NULL OR (jsonb_typeof({name}) = 'object' AND octet_length({name}::text) <= 2048 "
            f"AND NOT jsonb_path_exists({name}, '$.**.nonce'::jsonpath))", schema="public",
        )
    op.add_column("runtime_session_presence", sa.Column("last_accepted_at", sa.DateTime(timezone=True)),
                  schema="public")
    op.create_table(
        "runtime_presence_challenges",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("presence_uid", sa.Uuid(), nullable=False),
        sa.Column("intent_number", sa.BigInteger(), nullable=False),
        sa.Column("recovery_number", sa.BigInteger()),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("nonce_hash", sa.LargeBinary(), nullable=False),
        sa.Column("public_nonce", sa.LargeBinary(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["presence_uid"], ["public.runtime_session_presence.uid"],
                                name="fk_runtime_presence_challenge_exact_presence"),
        sa.CheckConstraint("intent_number > 0 AND (recovery_number IS NULL OR recovery_number > 0)",
                           name=op.f("ck_runtime_presence_challenges_numbers")),
        sa.CheckConstraint("fingerprint ~ '^[0-9a-f]{64}$' AND octet_length(public_nonce) = 32 "
                           "AND octet_length(nonce_hash) = 32", name=op.f("ck_runtime_presence_challenges_material")),
        sa.CheckConstraint("issued_at < expires_at AND expires_at <= issued_at + interval '60 seconds'",
                           name=op.f("ck_runtime_presence_challenges_period")),
        schema="public",
    )
    op.create_index("uq_runtime_presence_normal_proof", "runtime_presence_challenges",
                    ["presence_uid", "intent_number"], unique=True,
                    postgresql_where=sa.text("recovery_number IS NULL"), schema="public")
    op.create_index("uq_runtime_presence_recovery_proof", "runtime_presence_challenges",
                    ["presence_uid", "intent_number", "recovery_number"], unique=True,
                    postgresql_where=sa.text("recovery_number IS NOT NULL"), schema="public")
    op.create_index("ix_runtime_presence_proof_expiry", "runtime_presence_challenges", ["expires_at"], schema="public")
    op.create_table(
        "runtime_presence_admission",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("machine_certificate_uid", sa.Uuid()),
        sa.Column("accepted", ARRAY(sa.DateTime(timezone=True)), nullable=False),
        sa.ForeignKeyConstraint(["machine_certificate_uid"], ["public.machine_certificates.uid"],
                                name="fk_runtime_presence_admission_certificate"),
        sa.UniqueConstraint("machine_certificate_uid", name="uq_runtime_presence_admission_certificate"),
        sa.CheckConstraint("cardinality(accepted) <= 600 AND array_position(accepted, NULL) IS NULL",
                           name=op.f("ck_runtime_presence_admission_window")),
        schema="public",
    )
    op.create_index("uq_runtime_presence_admission_global", "runtime_presence_admission",
                    [sa.text("(machine_certificate_uid IS NULL)")], unique=True,
                    postgresql_where=sa.text("machine_certificate_uid IS NULL"), schema="public")
    op.execute("""
        CREATE FUNCTION public.lighthouse_clear_session_presence_proofs() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $clear$
        BEGIN
            DELETE FROM public.runtime_presence_challenges AS c USING public.runtime_session_presence AS p
            WHERE c.presence_uid = p.uid AND p.session_uid = NEW.uid;
            RETURN NEW;
        END $clear$;
        CREATE TRIGGER lighthouse_clear_session_presence_proofs
        AFTER UPDATE OF terminated_at ON public.runtime_sessions FOR EACH ROW
        WHEN (OLD.terminated_at IS NULL AND NEW.terminated_at IS NOT NULL)
        EXECUTE FUNCTION public.lighthouse_clear_session_presence_proofs();
    """)
    op.execute("""
        DO $grant$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
                GRANT SELECT, INSERT, DELETE ON public.runtime_presence_challenges TO lighthouse_runtime;
                GRANT SELECT, INSERT ON public.runtime_presence_admission TO lighthouse_runtime;
                GRANT UPDATE (accepted) ON public.runtime_presence_admission TO lighthouse_runtime;
                GRANT UPDATE (pending_intent, closed_intent, recovery_intent, accepted_receipt, last_accepted_at,
                              current_lease_expires_at, sequence, closed_intent_number)
                    ON public.runtime_session_presence TO lighthouse_runtime;
            END IF;
        END $grant$;
    """)


def downgrade() -> None:
    """Refuse to lose operational watermarks or extend replay authority."""
    op.execute("""
        DO $hold$ BEGIN
            IF EXISTS (SELECT 1 FROM public.runtime_presence_challenges)
               OR EXISTS (SELECT 1 FROM public.runtime_presence_admission)
               OR EXISTS (SELECT 1 FROM public.runtime_session_presence WHERE pending_intent IS NOT NULL
                          OR closed_intent IS NOT NULL OR recovery_intent IS NOT NULL OR accepted_receipt IS NOT NULL
                          OR last_accepted_at IS NOT NULL OR sequence <> 0 OR closed_intent_number <> 0) THEN
                RAISE EXCEPTION 'Presence or rate history must be preserved';
            END IF;
        END $hold$;
    """)
    op.execute("DROP TRIGGER lighthouse_clear_session_presence_proofs ON public.runtime_sessions")
    op.execute("DROP FUNCTION public.lighthouse_clear_session_presence_proofs()")
    op.drop_table("runtime_presence_admission", schema="public")
    op.drop_table("runtime_presence_challenges", schema="public")
    op.drop_column("runtime_session_presence", "last_accepted_at", schema="public")
    for name in ("accepted_receipt", "recovery_intent", "closed_intent", "pending_intent"):
        op.drop_constraint(op.f(f"ck_runtime_session_presence_{name}_bounds"), "runtime_session_presence",
                           type_="check", schema="public")
        op.drop_column("runtime_session_presence", name, schema="public")
