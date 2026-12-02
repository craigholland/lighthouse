"""Keep the exact integration immutable in both Session and current-presence history."""

from alembic import op
import sqlalchemy as sa

revision = "20261202_11"
down_revision = "20261202_10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add explicit integration only to newly bound Session operations."""
    op.add_column("runtime_authentication_operations", sa.Column("integration_uid", sa.Uuid()), schema="public")
    op.create_foreign_key(
        "fk_runtime_operation_exact_integration", "runtime_authentication_operations", "runtime_integrations",
        ["integration_uid", "runtime_uid"], ["uid", "runtime_uid"], source_schema="public", referent_schema="public",
    )
    op.create_check_constraint(
        op.f("ck_runtime_authentication_operations_session_integration"), "runtime_authentication_operations",
        "integration_uid IS NULL OR purpose IN ('session_create','session_replace')", schema="public",
    )
    op.execute("""
        CREATE FUNCTION public.lighthouse_guard_session_integration() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $guard$
        BEGIN
            IF TG_TABLE_NAME = 'runtime_authentication_operations' THEN
                IF NEW.integration_uid IS DISTINCT FROM OLD.integration_uid THEN
                    RAISE EXCEPTION 'The Session operation integration is immutable';
                END IF;
            ELSE
                IF NOT EXISTS (
                    SELECT 1 FROM public.runtime_sessions AS s
                    JOIN public.runtime_authentication_operations AS op ON op.uid = s.operation_uid
                    WHERE s.uid = NEW.session_uid AND op.integration_uid IS NOT DISTINCT FROM NEW.integration_uid
                ) THEN
                    RAISE EXCEPTION 'Current presence must retain the original Session integration';
                END IF;
            END IF;
            RETURN NEW;
        END $guard$;
        CREATE TRIGGER lighthouse_guard_operation_integration
        BEFORE UPDATE OF integration_uid ON public.runtime_authentication_operations
        FOR EACH ROW EXECUTE FUNCTION public.lighthouse_guard_session_integration();
        CREATE TRIGGER lighthouse_guard_presence_integration
        BEFORE INSERT OR UPDATE OF integration_uid ON public.runtime_session_presence
        FOR EACH ROW EXECUTE FUNCTION public.lighthouse_guard_session_integration();
    """)


def downgrade() -> None:
    """Hold rather than discard bound operation history."""
    op.execute("""
        DO $guard$ BEGIN
            IF EXISTS (SELECT 1 FROM public.runtime_authentication_operations WHERE integration_uid IS NOT NULL) THEN
                RAISE EXCEPTION 'Bound Session operation history must be preserved';
            END IF;
        END $guard$;
    """)
    op.execute("DROP TRIGGER lighthouse_guard_presence_integration ON public.runtime_session_presence")
    op.execute("DROP TRIGGER lighthouse_guard_operation_integration ON public.runtime_authentication_operations")
    op.execute("DROP FUNCTION public.lighthouse_guard_session_integration()")
    op.drop_constraint(op.f("ck_runtime_authentication_operations_session_integration"),
                       "runtime_authentication_operations", type_="check", schema="public")
    op.drop_constraint("fk_runtime_operation_exact_integration", "runtime_authentication_operations",
                       type_="foreignkey", schema="public")
    op.drop_column("runtime_authentication_operations", "integration_uid", schema="public")
