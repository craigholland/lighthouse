"""Add bounded Runtime authority after the Pass 2 Registry revision."""

from alembic import op
import sqlalchemy as sa

revision = "20261202_09"
down_revision = "20261202_08"
branch_labels = None
depends_on = None

_TABLES = (
    "runtime_authentication_keys",
    "machine_certificates",
    "runtime_key_transitions",
    "enrollment_authorizations",
    "runtime_authentication_operations",
    "runtime_authentication_challenges",
    "runtime_sessions",
    "runtime_credential_retirements",
    "runtime_recovery_receipts",
)


def upgrade() -> None:
    """Append constrained credential and lease storage without changing Registry identities."""
    op.add_column("agent_runtimes", sa.Column("fence_counter", sa.BigInteger(), nullable=False,
                                              server_default=sa.text("0")), schema="public")
    op.create_check_constraint(op.f("ck_agent_runtimes_fence_counter"), "agent_runtimes",
                               "fence_counter >= 0", schema="public")
    op.create_unique_constraint("uq_registry_association_binding", "runtime_machine_associations",
                                ["uid", "runtime_uid", "machine_uid"], schema="public")
    op.create_unique_constraint("uq_runtime_association_owner", "runtime_machine_associations",
                                ["uid", "runtime_uid"], schema="public")
    op.create_table(
        "runtime_authentication_keys",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("runtime_uid", sa.Uuid(), nullable=False),
        sa.Column("public_spki", sa.LargeBinary(), nullable=False),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("algorithm", sa.Text(), nullable=False),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("proven_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["runtime_uid"],
            ["public.agent_runtimes.uid"],
            name="fk_runtimeauthenticationkey_runtime_uid",
        ),
        sa.UniqueConstraint("fingerprint", name="uq_runtimeauthenticationkey_1"),
        sa.UniqueConstraint("uid", "runtime_uid", "authority_epoch", name="uq_runtimeauthenticationkey_2"),
        sa.UniqueConstraint("uid", "runtime_uid", name="uq_runtime_key_owner"),
        sa.CheckConstraint(
            "algorithm = 'ecdsa-p256-sha256' AND octet_length(public_spki) = 91 AND fingerprint ~ '^[0-9a-f]{64}$' "
            "AND authority_epoch > 0",
            name=op.f("ck_runtime_authentication_keys_profile"),
        ),
        sa.CheckConstraint(
            "state IN ('candidate','active','revoked') AND (state = 'revoked') = (revoked_at IS NOT NULL) AND (state "
            "<> 'active' OR (proven_at IS NOT NULL AND activated_at IS NOT NULL)) AND (proven_at IS NULL OR proven_at "
            ">= created_at) AND (activated_at IS NULL OR (proven_at IS NOT NULL AND activated_at >= proven_at)) AND "
            "(revoked_at IS NULL OR revoked_at >= created_at)",
            name=op.f("ck_runtime_authentication_keys_lifecycle"),
        ),
        schema="public",
    )
    op.create_index("uq_runtime_one_active_key", "runtime_authentication_keys", ["runtime_uid"],
                    unique=True, postgresql_where=sa.text("state = 'active'"), schema="public")
    op.create_table(
        "machine_certificates",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("machine_uid", sa.Uuid(), nullable=False),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("issuer_fingerprint", sa.Text(), nullable=False),
        sa.Column("public_key_fingerprint", sa.Text(), nullable=False),
        sa.Column("serial", sa.Text(), nullable=False),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=False),
        sa.Column("not_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("network_revocation_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["machine_uid"],
            ["public.machines.uid"],
            name="fk_machinecertificate_machine_uid",
        ),
        sa.UniqueConstraint("fingerprint", name="uq_machinecertificate_1"),
        sa.UniqueConstraint("issuer_fingerprint", "serial", name="uq_machinecertificate_2"),
        sa.UniqueConstraint("uid", "machine_uid", "authority_epoch", name="uq_machinecertificate_3"),
        sa.CheckConstraint(
            "fingerprint ~ '^[0-9a-f]{64}$' AND issuer_fingerprint ~ '^[0-9a-f]{64}$' AND public_key_fingerprint ~ "
            "'^[0-9a-f]{64}$' AND serial ~ '^[1-9a-f][0-9a-f]{0,39}$' AND authority_epoch > 0 AND not_after > "
            "not_before",
            name=op.f("ck_machine_certificates_profile"),
        ),
        sa.CheckConstraint(
            "state IN ('registered','active','revoked') AND (state = 'revoked') = (revoked_at IS NOT NULL) AND (state "
            "<> 'active' OR (observed_at IS NOT NULL AND activated_at IS NOT NULL)) AND (observed_at IS NULL OR "
            "observed_at >= registered_at) AND (activated_at IS NULL OR activated_at >= registered_at) AND "
            "(revoked_at IS NULL OR revoked_at >= registered_at) AND (network_revocation_observed_at IS NULL OR "
            "(revoked_at IS NOT NULL AND network_revocation_observed_at >= revoked_at))",
            name=op.f("ck_machine_certificates_lifecycle"),
        ),
        schema="public",
    )
    op.create_index("ix_machine_certificates_machine", "machine_certificates", ["machine_uid"], schema="public")
    op.create_table(
        "runtime_key_transitions",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("runtime_uid", sa.Uuid(), nullable=False),
        sa.Column("source_key_uid", sa.Uuid(), nullable=True),
        sa.Column("source_key_state", sa.Text(), nullable=True),
        sa.Column("source_association_uid", sa.Uuid(), nullable=True),
        sa.Column("source_association_open", sa.Boolean(), nullable=True),
        sa.Column("machine_uid", sa.Uuid(), nullable=False),
        sa.Column("machine_certificate_uid", sa.Uuid(), nullable=False),
        sa.Column("candidate_key_uid", sa.Uuid(), nullable=True),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("proven_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result_association_uid", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["runtime_uid"],
            ["public.agent_runtimes.uid"],
            name="fk_runtimekeytransition_runtime_uid",
        ),
        sa.ForeignKeyConstraint(
            ["source_key_uid","runtime_uid"],
            ["public.runtime_authentication_keys.uid","public.runtime_authentication_keys.runtime_uid"],
            name="fk_runtimekeytransition_source_key_uid",
        ),
        sa.ForeignKeyConstraint(
            ["source_association_uid","runtime_uid"],
            ["public.runtime_machine_associations.uid","public.runtime_machine_associations.runtime_uid"],
            name="fk_runtimekeytransition_source_association_uid",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_key_uid","runtime_uid","authority_epoch"],
            ["public.runtime_authentication_keys.uid","public.runtime_authentication_keys.runtime_uid","public.runtime_authentication_keys.authority_epoch"],
            name="fk_runtimekeytransition_candidate_key_uid",
        ),
        sa.ForeignKeyConstraint(
            ["result_association_uid","runtime_uid","machine_uid"],
            ["public.runtime_machine_associations.uid","public.runtime_machine_associations.runtime_uid","public.runtime_machine_associations.machine_uid"],
            name="fk_runtimekeytransition_result_association_uid",
        ),
        sa.ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["public.machine_certificates.uid","public.machine_certificates.machine_uid","public.machine_certificates.authority_epoch"],
            name="fk_runtimekeytransition_exact_certificate",
        ),
        sa.CheckConstraint(
            "kind IN ('rotate','migrate','force_migrate') AND length(reason) BETWEEN 1 AND 512 AND authority_epoch > "
            "0 AND expires_at > created_at AND expires_at <= created_at + interval '15 minutes'",
            name=op.f("ck_runtime_key_transitions_profile"),
        ),
        sa.CheckConstraint(
            "(source_key_uid IS NULL) = (source_key_state IS NULL) AND "
            "(source_association_uid IS NULL) = (source_association_open IS NULL) AND "
            "(source_key_state IS NULL OR source_key_state IN ('active','revoked')) AND "
            "(kind = 'force_migrate' OR (source_key_state IS NOT DISTINCT FROM 'active' "
            "AND source_association_open IS TRUE))",
            name=op.f("ck_runtime_key_transitions_source"),
        ),
        sa.CheckConstraint(
            "state IN ('prepared','proven','activated','cancelled','expired') AND (state IN "
            "('activated','cancelled','expired')) = (finished_at IS NOT NULL) AND (state NOT IN "
            "('proven','activated') OR (candidate_key_uid IS NOT NULL AND proven_at IS NOT NULL)) AND (state = "
            "'activated') = (result_association_uid IS NOT NULL)",
            name=op.f("ck_runtime_key_transitions_lifecycle"),
        ),
        schema="public",
    )
    op.create_index("uq_runtime_open_key_transition", "runtime_key_transitions", ["runtime_uid"],
                    unique=True, postgresql_where=sa.text("finished_at IS NULL"), schema="public")
    op.create_table(
        "enrollment_authorizations",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("runtime_uid", sa.Uuid(), nullable=False),
        sa.Column("machine_uid", sa.Uuid(), nullable=False),
        sa.Column("machine_certificate_uid", sa.Uuid(), nullable=False),
        sa.Column("association_uid", sa.Uuid(), nullable=True),
        sa.Column("transition_uid", sa.Uuid(), nullable=True),
        sa.Column("owner_operation_uid", sa.Uuid(), nullable=False),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("verifier", sa.LargeBinary(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["runtime_uid"],
            ["public.agent_runtimes.uid"],
            name="fk_enrollmentauthorization_runtime_uid",
        ),
        sa.ForeignKeyConstraint(
            ["association_uid"],
            ["public.runtime_machine_associations.uid"],
            name="fk_enrollmentauthorization_association_uid",
        ),
        sa.ForeignKeyConstraint(
            ["transition_uid"],
            ["public.runtime_key_transitions.uid"],
            name="fk_enrollmentauthorization_transition_uid",
        ),
        sa.ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["public.machine_certificates.uid","public.machine_certificates.machine_uid","public.machine_certificates.authority_epoch"],
            name="fk_enrollmentauthorization_exact_certificate",
        ),
        sa.UniqueConstraint("verifier", name="uq_enrollmentauthorization_1"),
        sa.UniqueConstraint("owner_operation_uid", name="uq_enrollmentauthorization_2"),
        sa.CheckConstraint(
            "authority_epoch > 0 AND octet_length(verifier) = 32 AND (purpose = 'initial' AND transition_uid IS NULL "
            "AND association_uid IS NOT NULL OR purpose = 'transition' AND transition_uid IS NOT NULL) AND expires_at "
            "> issued_at AND expires_at <= issued_at + interval '15 minutes' AND (consumed_at IS NULL OR consumed_at "
            "BETWEEN issued_at AND expires_at) AND (revoked_at IS NULL OR revoked_at >= issued_at)",
            name=op.f("ck_enrollment_authorizations_profile"),
        ),
        schema="public",
    )
    op.create_index("uq_runtime_unused_enrollment", "enrollment_authorizations", ["runtime_uid","purpose"],
                    unique=True, postgresql_where=sa.text("consumed_at IS NULL AND revoked_at IS NULL"), schema="public")
    op.create_table(
        "runtime_authentication_operations",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("runtime_uid", sa.Uuid(), nullable=False),
        sa.Column("authentication_key_uid", sa.Uuid(), nullable=False),
        sa.Column("machine_uid", sa.Uuid(), nullable=False),
        sa.Column("machine_certificate_uid", sa.Uuid(), nullable=False),
        sa.Column("association_uid", sa.Uuid(), nullable=True),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("authorization_uid", sa.Uuid(), nullable=True),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("execution_verifier", sa.LargeBinary(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("proposal_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recovery_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expected_session_uid", sa.Uuid(), nullable=True),
        sa.Column("expected_session_lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expected_counter", sa.BigInteger(), nullable=True),
        sa.Column("proposed_session_uid", sa.Uuid(), nullable=True),
        sa.Column("proposed_counter", sa.BigInteger(), nullable=True),
        sa.Column("original_challenge_uid", sa.Uuid(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_owner_session_uid", sa.Uuid(), nullable=True),
        sa.Column("approved_owner_grant_uid", sa.Uuid(), nullable=True),
        sa.Column("approval_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result_session_uid", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["authorization_uid"],
            ["public.enrollment_authorizations.uid"],
            name="fk_runtimeauthenticationoperation_authorization_uid",
        ),
        sa.ForeignKeyConstraint(
            ["approved_owner_session_uid"],
            ["public.owner_sessions.uid"],
            name="fk_runtimeauthenticationoperation_approved_owner_session_uid",
        ),
        sa.ForeignKeyConstraint(
            ["approved_owner_grant_uid"],
            ["public.owner_grants.uid"],
            name="fk_runtimeauthenticationoperation_approved_owner_grant_uid",
        ),
        sa.ForeignKeyConstraint(
            ["authentication_key_uid","runtime_uid","authority_epoch"],
            ["public.runtime_authentication_keys.uid","public.runtime_authentication_keys.runtime_uid","public.runtime_authentication_keys.authority_epoch"],
            name="fk_runtimeauthenticationoperation_exact_key",
        ),
        sa.ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["public.machine_certificates.uid","public.machine_certificates.machine_uid","public.machine_certificates.authority_epoch"],
            name="fk_runtimeauthenticationoperation_exact_certificate",
        ),
        sa.ForeignKeyConstraint(
            ["association_uid","runtime_uid","machine_uid"],
            ["public.runtime_machine_associations.uid","public.runtime_machine_associations.runtime_uid","public.runtime_machine_associations.machine_uid"],
            name="fk_runtimeauthenticationoperation_exact_association",
        ),
        sa.UniqueConstraint("execution_verifier", name="uq_runtimeauthenticationoperation_1"),
        sa.UniqueConstraint("proposed_session_uid", name="uq_runtimeauthenticationoperation_2"),
        sa.UniqueConstraint("uid", "runtime_uid", "authority_epoch", "authentication_key_uid", "machine_uid", "machine_certificate_uid", name="uq_runtimeauthenticationoperation_3"),
        sa.UniqueConstraint("uid", "runtime_uid", "authority_epoch", "authentication_key_uid", "machine_uid", "machine_certificate_uid", "association_uid", "proposed_session_uid", "proposed_counter", name="uq_runtimeauthenticationoperation_4"),
        sa.CheckConstraint(
            "purpose IN ('enrollment','transition','session_create','session_replace') AND authority_epoch > 0 AND "
            "proposal_expires_at >= created_at AND recovery_expires_at > created_at AND recovery_expires_at <= "
            "created_at + interval '24 hours'",
            name=op.f("ck_runtime_authentication_operations_profile"),
        ),
        sa.CheckConstraint(
            "((purpose IN ('session_create','session_replace') AND ("
            "(execution_verifier IS NOT NULL AND octet_length(execution_verifier) = 32) OR "
            "(execution_verifier IS NULL AND outcome IS NOT NULL AND resolved_at IS NOT NULL)) "
            "AND association_uid IS NOT NULL AND authorization_uid IS NULL AND "
            "expected_counter IS NOT NULL AND expected_counter >= 0 AND proposed_counter IS NOT NULL AND "
            "proposed_counter = expected_counter + 1 AND proposed_session_uid IS NOT NULL) OR (purpose IN "
            "('enrollment','transition') AND authorization_uid IS NOT NULL AND execution_verifier IS NULL AND "
            "expected_session_uid IS NULL AND expected_counter IS NULL AND proposed_counter IS NULL AND "
            "proposed_session_uid IS NULL)) AND (expected_session_uid IS NULL) = (expected_session_lease_expires_at "
            "IS NULL)",
            name=op.f("ck_runtime_authentication_operations_proposal"),
        ),
        sa.CheckConstraint(
            "(approved_owner_session_uid IS NULL) = (approved_owner_grant_uid IS NULL) AND "
            "(approved_owner_session_uid IS NULL) = (approval_expires_at IS NULL) AND (approved_owner_session_uid IS "
            "NULL OR purpose = 'session_replace') AND (outcome IS NULL) = (resolved_at IS NULL) AND (outcome IS NULL "
            "OR outcome IN ('committed','stale','expired','revoked')) AND (result_session_uid IS NOT NULL) = "
            "COALESCE(outcome = 'committed' AND proposed_session_uid IS NOT NULL,false) AND (result_session_uid IS "
            "NULL OR result_session_uid = proposed_session_uid)",
            name=op.f("ck_runtime_authentication_operations_receipt"),
        ),
        schema="public",
    )
    op.create_index("ix_runtime_operations_runtime", "runtime_authentication_operations", ["runtime_uid"], schema="public")
    op.create_table(
        "runtime_authentication_challenges",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("runtime_uid", sa.Uuid(), nullable=False),
        sa.Column("authentication_key_uid", sa.Uuid(), nullable=False),
        sa.Column("machine_uid", sa.Uuid(), nullable=False),
        sa.Column("machine_certificate_uid", sa.Uuid(), nullable=False),
        sa.Column("association_uid", sa.Uuid(), nullable=True),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("operation_uid", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("nonce_verifier", sa.LargeBinary(), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["operation_uid"],
            ["public.runtime_authentication_operations.uid"],
            name="fk_runtimeauthenticationchallenge_operation_uid",
        ),
        sa.ForeignKeyConstraint(
            ["authentication_key_uid","runtime_uid","authority_epoch"],
            ["public.runtime_authentication_keys.uid","public.runtime_authentication_keys.runtime_uid","public.runtime_authentication_keys.authority_epoch"],
            name="fk_runtimeauthenticationchallenge_exact_key",
        ),
        sa.ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["public.machine_certificates.uid","public.machine_certificates.machine_uid","public.machine_certificates.authority_epoch"],
            name="fk_runtimeauthenticationchallenge_exact_certificate",
        ),
        sa.ForeignKeyConstraint(
            ["association_uid","runtime_uid","machine_uid"],
            ["public.runtime_machine_associations.uid","public.runtime_machine_associations.runtime_uid","public.runtime_machine_associations.machine_uid"],
            name="fk_runtimeauthenticationchallenge_exact_association",
        ),
        sa.ForeignKeyConstraint(
            ["operation_uid","runtime_uid","authority_epoch","authentication_key_uid","machine_uid","machine_certificate_uid"],
            ["public.runtime_authentication_operations.uid","public.runtime_authentication_operations.runtime_uid","public.runtime_authentication_operations.authority_epoch","public.runtime_authentication_operations.authentication_key_uid","public.runtime_authentication_operations.machine_uid","public.runtime_authentication_operations.machine_certificate_uid"],
            name="fk_runtimeauthenticationchallenge_exact_operation",
        ),
        sa.UniqueConstraint("nonce_verifier", name="uq_runtimeauthenticationchallenge_1"),
        sa.CheckConstraint(
            "purpose IN "
            "('enrollment_complete','transition_proof','session_create','session_replacement_proposal','session_repla"
            "ce','operation_recovery','session_inspect') AND authority_epoch > 0 AND ((nonce_verifier IS NOT NULL AND octet_length(nonce_verifier)=32) OR (nonce_verifier IS NULL AND (consumed_at IS NOT NULL OR invalidated_at IS NOT NULL))) "
            "AND expires_at > issued_at AND expires_at <= issued_at + interval '60 seconds' AND (consumed_at IS NULL "
            "OR consumed_at >= issued_at AND consumed_at < expires_at) AND (invalidated_at IS NULL OR invalidated_at "
            ">= issued_at) AND (consumed_at IS NULL OR invalidated_at IS NULL)",
            name=op.f("ck_runtime_authentication_challenges_profile"),
        ),
        sa.UniqueConstraint("uid", "operation_uid", name="uq_runtime_challenge_original_binding"),
        schema="public",
    )
    op.create_index("ix_runtime_challenges_operation", "runtime_authentication_challenges", ["operation_uid"], schema="public")
    op.create_index("ix_runtime_challenges_admission", "runtime_authentication_challenges", ["machine_certificate_uid","issued_at"], schema="public")
    op.create_table(
        "runtime_sessions",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("runtime_uid", sa.Uuid(), nullable=False),
        sa.Column("authentication_key_uid", sa.Uuid(), nullable=False),
        sa.Column("machine_uid", sa.Uuid(), nullable=False),
        sa.Column("machine_certificate_uid", sa.Uuid(), nullable=False),
        sa.Column("association_uid", sa.Uuid(), nullable=False),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("operation_uid", sa.Uuid(), nullable=False),
        sa.Column("fence_counter", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("terminated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("termination_reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["operation_uid"],
            ["public.runtime_authentication_operations.uid"],
            name="fk_runtimesession_operation_uid",
        ),
        sa.ForeignKeyConstraint(
            ["authentication_key_uid","runtime_uid","authority_epoch"],
            ["public.runtime_authentication_keys.uid","public.runtime_authentication_keys.runtime_uid","public.runtime_authentication_keys.authority_epoch"],
            name="fk_runtimesession_exact_key",
        ),
        sa.ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["public.machine_certificates.uid","public.machine_certificates.machine_uid","public.machine_certificates.authority_epoch"],
            name="fk_runtimesession_exact_certificate",
        ),
        sa.ForeignKeyConstraint(
            ["association_uid","runtime_uid","machine_uid"],
            ["public.runtime_machine_associations.uid","public.runtime_machine_associations.runtime_uid","public.runtime_machine_associations.machine_uid"],
            name="fk_runtimesession_exact_association",
        ),
        sa.ForeignKeyConstraint(
            ["operation_uid","runtime_uid","authority_epoch","authentication_key_uid","machine_uid","machine_certificate_uid","association_uid","uid","fence_counter"],
            ["public.runtime_authentication_operations.uid","public.runtime_authentication_operations.runtime_uid","public.runtime_authentication_operations.authority_epoch","public.runtime_authentication_operations.authentication_key_uid","public.runtime_authentication_operations.machine_uid","public.runtime_authentication_operations.machine_certificate_uid","public.runtime_authentication_operations.association_uid","public.runtime_authentication_operations.proposed_session_uid","public.runtime_authentication_operations.proposed_counter"],
            name="fk_runtimesession_exact_operation",
        ),
        sa.UniqueConstraint("operation_uid", name="uq_runtimesession_1"),
        sa.UniqueConstraint("runtime_uid", "authority_epoch", "fence_counter", name="uq_runtimesession_2"),
        sa.CheckConstraint(
            "authority_epoch > 0 AND fence_counter > 0 AND lease_expires_at = created_at + interval '60 seconds' AND "
            "(terminated_at IS NULL) = (termination_reason IS NULL) AND (terminated_at IS NULL OR terminated_at >= "
            "created_at)",
            name=op.f("ck_runtime_sessions_lease"),
        ),
        sa.UniqueConstraint("uid", "operation_uid", name="uq_runtime_session_original_binding"),
        schema="public",
    )
    op.create_index("uq_runtime_one_open_session", "runtime_sessions", ["runtime_uid"],
                    unique=True, postgresql_where=sa.text("terminated_at IS NULL"), schema="public")
    op.create_index("ix_runtime_sessions_certificate", "runtime_sessions", ["machine_certificate_uid"], schema="public")
    op.create_table(
        "runtime_credential_retirements",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("source_operation_uid", sa.Uuid(), nullable=False),
        sa.Column("source_epoch", sa.BigInteger(), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.UniqueConstraint("kind", "fingerprint", name="uq_runtimecredentialretirement_1"),
        sa.CheckConstraint(
            "kind IN ('runtime_key','machine_certificate','machine_public_key','machine_issuer_serial') AND fingerprint ~ '^[0-9a-f]{64}$' AND source_epoch > 0 "
            "AND reason IN ('owner_recovery','database_restore')",
            name=op.f("ck_runtime_credential_retirements_profile"),
        ),
        schema="public",
    )
    op.create_foreign_key(
        "fk_runtime_operation_original_challenge", "runtime_authentication_operations",
        "runtime_authentication_challenges", ["original_challenge_uid", "uid"], ["uid", "operation_uid"],
        source_schema="public", referent_schema="public",
    )
    op.create_foreign_key(
        "fk_runtime_operation_original_result", "runtime_authentication_operations",
        "runtime_sessions", ["result_session_uid", "uid"], ["uid", "operation_uid"],
        source_schema="public", referent_schema="public",
    )
    _create_recovery_receipts()
    _registry_close_profile(expanded=True)
    _upgrade_audit()
    _install_one_way_guards()
    _install_retention()
    _grant_runtime()


def _create_recovery_receipts() -> None:
    """Bind public trust retirement to the exact committed protected Owner action."""
    op.create_table("runtime_recovery_receipts",
        sa.Column("uid",sa.Uuid(),primary_key=True),
        sa.Column("installation_uid",sa.Uuid(),nullable=False),
        sa.Column("source_operation_uid",sa.Uuid(),nullable=False),
        sa.Column("inventory_digest",sa.Text(),nullable=False),
        sa.Column("authority_epoch",sa.BigInteger(),nullable=False,unique=True),
        sa.Column("recovered_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("missing_records",sa.Integer(),nullable=False),
        sa.ForeignKeyConstraint(["uid"],["public.owner_operator_operations.uid"],
                                name="fk_runtime_recovery_operator"),
        sa.CheckConstraint("inventory_digest ~ '^[0-9a-f]{64}$' AND authority_epoch > 1 AND missing_records >= 0",
                           name=op.f("ck_runtime_recovery_receipts_profile")),
        schema="public",
    )


def _registry_close_profile(*, expanded: bool) -> None:
    """Distinguish conservative recovery closure from ordinary association changes."""
    table = "runtime_machine_associations"
    name = op.f("ck_runtime_machine_associations_valid_interval")
    reasons = "'explicit','reassigned','runtime_retired','machine_retired'"
    if expanded:
        reasons += ",'recovery'"
    op.drop_constraint(name,table,schema="public",type_="check")
    op.create_check_constraint(name,table,
        "(ended_at IS NULL AND close_reason IS NULL) OR (ended_at IS NOT NULL AND ended_at >= started_at "
        f"AND close_reason IS NOT NULL AND close_reason IN ({reasons}))",schema="public")


def _install_one_way_guards() -> None:
    """Constrain irreversible authority transitions even when SQL grants allow an update."""
    op.execute("""
        CREATE FUNCTION public.runtime_authority_history_once() RETURNS trigger
        LANGUAGE plpgsql AS $history$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF TG_TABLE_NAME = 'runtime_authentication_challenges' THEN
                    IF NEW.nonce_verifier IS NULL THEN
                        RAISE EXCEPTION 'New Runtime challenge requires its verifier' USING ERRCODE = '23514';
                    END IF;
                ELSIF NEW.purpose IN ('session_create', 'session_replace') AND NEW.execution_verifier IS NULL THEN
                    RAISE EXCEPTION 'New Runtime operation requires its verifier' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF TG_TABLE_NAME = 'agent_runtimes' THEN
                IF NEW.fence_counter < OLD.fence_counter OR NEW.fence_counter - OLD.fence_counter > 1 THEN
                    RAISE EXCEPTION 'Runtime fence must advance one step' USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'runtime_authentication_challenges' THEN
                IF NEW.nonce_verifier IS DISTINCT FROM OLD.nonce_verifier THEN
                    IF OLD.nonce_verifier IS NULL OR NEW.nonce_verifier IS NOT NULL
                       OR OLD.expires_at > pg_catalog.clock_timestamp()
                       OR (to_jsonb(NEW) - ARRAY['nonce_verifier', 'invalidated_at']) IS DISTINCT FROM
                          (to_jsonb(OLD) - ARRAY['nonce_verifier', 'invalidated_at'])
                       OR (OLD.invalidated_at IS NOT NULL AND NEW.invalidated_at IS DISTINCT FROM OLD.invalidated_at)
                       OR (OLD.consumed_at IS NOT NULL AND NEW.invalidated_at IS NOT NULL)
                       OR (OLD.consumed_at IS NULL AND NEW.invalidated_at IS NULL) THEN
                        RAISE EXCEPTION 'Runtime nonce redaction is irreversible and expiry-bound' USING ERRCODE = '23514';
                    END IF;
                ELSIF OLD.consumed_at IS NOT NULL OR OLD.invalidated_at IS NOT NULL OR
                      (NEW.consumed_at IS NULL AND NEW.invalidated_at IS NULL) THEN
                    RAISE EXCEPTION 'Runtime challenge is terminal' USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'runtime_sessions' THEN
                IF OLD.terminated_at IS NOT NULL OR NEW.terminated_at IS NULL THEN
                    RAISE EXCEPTION 'Runtime Session closure is irreversible' USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'enrollment_authorizations' THEN
                IF OLD.consumed_at IS NOT NULL AND OLD.consumed_at IS DISTINCT FROM NEW.consumed_at OR
                   OLD.revoked_at IS NOT NULL AND
                   (OLD.revoked_at IS DISTINCT FROM NEW.revoked_at OR
                    OLD.consumed_at IS DISTINCT FROM NEW.consumed_at) THEN
                    RAISE EXCEPTION 'Enrollment use and revocation are irreversible' USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'runtime_authentication_operations' THEN
                IF NEW.execution_verifier IS DISTINCT FROM OLD.execution_verifier THEN
                    IF OLD.execution_verifier IS NULL OR NEW.execution_verifier IS NOT NULL
                       OR OLD.recovery_expires_at > pg_catalog.clock_timestamp()
                       OR (to_jsonb(NEW) - ARRAY['execution_verifier', 'outcome', 'resolved_at']) IS DISTINCT FROM
                          (to_jsonb(OLD) - ARRAY['execution_verifier', 'outcome', 'resolved_at'])
                       OR (OLD.outcome IS NOT NULL AND (NEW.outcome, NEW.resolved_at)
                           IS DISTINCT FROM (OLD.outcome, OLD.resolved_at))
                       OR (OLD.outcome IS NULL AND (NEW.outcome IS DISTINCT FROM 'expired'
                           OR NEW.resolved_at IS NULL OR NEW.resolved_at < OLD.recovery_expires_at)) THEN
                        RAISE EXCEPTION 'Runtime verifier redaction is irreversible and expiry-bound' USING ERRCODE = '23514';
                    END IF;
                ELSIF OLD.outcome IS NOT NULL OR
                   (OLD.original_challenge_uid IS NOT NULL AND
                    OLD.original_challenge_uid IS DISTINCT FROM NEW.original_challenge_uid) OR
                   (OLD.verified_at IS NOT NULL AND OLD.verified_at IS DISTINCT FROM NEW.verified_at) OR
                   (OLD.approved_owner_grant_uid IS NOT NULL AND
                    (OLD.approved_owner_grant_uid, OLD.approved_owner_session_uid, OLD.approval_expires_at)
                    IS DISTINCT FROM
                    (NEW.approved_owner_grant_uid, NEW.approved_owner_session_uid, NEW.approval_expires_at)) THEN
                    RAISE EXCEPTION 'Runtime operation evidence cannot be replaced' USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'runtime_key_transitions' THEN
                IF OLD.finished_at IS NOT NULL OR
                   (OLD.state = 'prepared' AND NEW.state = 'activated') OR
                   (OLD.state = 'proven' AND NEW.state = 'prepared') OR
                   (OLD.candidate_key_uid IS NOT NULL AND OLD.candidate_key_uid IS DISTINCT FROM NEW.candidate_key_uid) OR
                   (OLD.proven_at IS NOT NULL AND OLD.proven_at IS DISTINCT FROM NEW.proven_at) THEN
                    RAISE EXCEPTION 'Runtime transition evidence cannot be replaced' USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'runtime_authentication_keys' THEN
                IF OLD.proven_at IS NOT NULL AND OLD.proven_at IS DISTINCT FROM NEW.proven_at
                   OR OLD.revoked_at IS NOT NULL AND
                      (NEW.revoked_at IS DISTINCT FROM OLD.revoked_at OR NEW.state IS DISTINCT FROM OLD.state)
                   OR OLD.activated_at IS NOT NULL AND
                      (OLD.activated_at IS DISTINCT FROM NEW.activated_at OR NEW.state NOT IN ('active','revoked')) THEN
                    RAISE EXCEPTION 'Runtime key evidence cannot be replaced' USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'machine_certificates' THEN
                IF OLD.revoked_at IS NOT NULL AND
                   (NEW.revoked_at IS DISTINCT FROM OLD.revoked_at OR NEW.state IS DISTINCT FROM OLD.state)
                   OR OLD.activated_at IS NOT NULL AND
                      (OLD.activated_at IS DISTINCT FROM NEW.activated_at OR NEW.state NOT IN ('active','revoked')) THEN
                    RAISE EXCEPTION 'Credential authority cannot be restored' USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END $history$;
    """)
    for name in (*_TABLES, "agent_runtimes"):
        if name not in ("runtime_credential_retirements","runtime_recovery_receipts"):
            events = ("INSERT OR UPDATE" if name in (
                "runtime_authentication_challenges", "runtime_authentication_operations",
            ) else "UPDATE")
            op.execute(f"CREATE TRIGGER runtime_history_once BEFORE {events} ON public.{name} "
                       "FOR EACH ROW EXECUTE FUNCTION public.runtime_authority_history_once()")


def _upgrade_audit() -> None:
    """Extend actor vocabulary without reclassifying existing Owner Sessions."""
    for name in ("runtime_uid", "machine_uid", "authentication_key_uid",
                 "machine_certificate_uid", "association_uid", "runtime_session_uid"):
        op.add_column("audit_events", sa.Column(name, sa.Uuid()), schema="public")
    _audit_attribution(expanded=True)


def _audit_attribution(*, expanded: bool) -> None:
    """Apply the matching audit actor constraints for each schema direction."""
    for suffix in ("valid_actor", "actor_attribution"):
        op.drop_constraint(op.f("ck_audit_events_" + suffix), "audit_events", schema="public", type_="check")
    actors = "actor IN ('owner','operator','unverified')"
    attribution = ("(actor = 'owner' AND actor_uid IS NOT NULL) OR "
                   "(actor = 'operator') OR (actor = 'unverified' AND actor_uid IS NULL)")
    if expanded:
        actors = "actor IN ('owner','operator','unverified','runtime','machine')"
        attribution += (" OR (actor = 'runtime' AND actor_uid IS NOT NULL AND runtime_uid IS NOT NULL "
                        "AND actor_uid = runtime_uid AND session_uid IS NULL)"
                        " OR (actor = 'machine' AND actor_uid IS NOT NULL AND machine_uid IS NOT NULL "
                        "AND actor_uid = machine_uid AND session_uid IS NULL)")
    for suffix, condition in (("valid_actor", actors), ("actor_attribution", attribution)):
        op.create_check_constraint(op.f("ck_audit_events_" + suffix), "audit_events", condition, schema="public")


def _install_retention() -> None:
    """Grant one finite redaction capability without writable secret columns."""
    op.create_index("ix_runtime_operations_retention", "runtime_authentication_operations",
                    ["recovery_expires_at", "uid"], schema="public",
                    postgresql_where=sa.text("execution_verifier IS NOT NULL"))
    op.create_index("ix_runtime_challenges_retention", "runtime_authentication_challenges",
                    ["expires_at", "uid"], schema="public",
                    postgresql_where=sa.text("nonce_verifier IS NOT NULL"))
    op.execute("""
        CREATE FUNCTION public.lighthouse_expire_runtime_verifiers() RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $retention$
        DECLARE boundary timestamptz := pg_catalog.clock_timestamp();
        BEGIN
            WITH due AS (
                SELECT uid FROM public.runtime_authentication_operations
                WHERE execution_verifier IS NOT NULL AND recovery_expires_at <= boundary
                ORDER BY recovery_expires_at, uid LIMIT 128 FOR UPDATE SKIP LOCKED
            )
            UPDATE public.runtime_authentication_operations AS op
            SET execution_verifier = NULL, outcome = coalesce(op.outcome, 'expired'),
                resolved_at = coalesce(op.resolved_at, boundary)
            FROM due WHERE op.uid = due.uid;

            WITH due AS (
                SELECT uid FROM public.runtime_authentication_challenges
                WHERE nonce_verifier IS NOT NULL AND expires_at <= boundary
                ORDER BY expires_at, uid LIMIT 512 FOR UPDATE SKIP LOCKED
            )
            UPDATE public.runtime_authentication_challenges AS challenge
            SET nonce_verifier = NULL, invalidated_at = CASE
                WHEN challenge.consumed_at IS NULL THEN coalesce(challenge.invalidated_at, boundary)
                ELSE challenge.invalidated_at END
            FROM due WHERE challenge.uid = due.uid;
        END $retention$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.lighthouse_expire_runtime_verifiers() FROM PUBLIC")


def _grant_runtime() -> None:
    """Allow reads, appends and only explicitly mutable lifecycle columns."""
    op.execute("""DO $grant_runtime$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='lighthouse_runtime') THEN
            GRANT EXECUTE ON FUNCTION public.lighthouse_expire_runtime_verifiers() TO lighthouse_runtime;
            GRANT UPDATE (fence_counter) ON public.agent_runtimes TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.runtime_authentication_keys TO lighthouse_runtime;
            GRANT UPDATE (state, proven_at, activated_at, revoked_at)
                ON public.runtime_authentication_keys TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.machine_certificates TO lighthouse_runtime;
            GRANT UPDATE (state, observed_at, activated_at, revoked_at, network_revocation_observed_at)
                ON public.machine_certificates TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.runtime_key_transitions TO lighthouse_runtime;
            GRANT UPDATE (candidate_key_uid, state, proven_at, finished_at, result_association_uid)
                ON public.runtime_key_transitions TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.enrollment_authorizations TO lighthouse_runtime;
            GRANT UPDATE (consumed_at, revoked_at)
                ON public.enrollment_authorizations TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.runtime_authentication_operations TO lighthouse_runtime;
            GRANT UPDATE (original_challenge_uid, verified_at, approved_owner_session_uid, approved_owner_grant_uid, approval_expires_at, outcome, resolved_at, result_session_uid)
                ON public.runtime_authentication_operations TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.runtime_authentication_challenges TO lighthouse_runtime;
            GRANT UPDATE (consumed_at, invalidated_at)
                ON public.runtime_authentication_challenges TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.runtime_sessions TO lighthouse_runtime;
            GRANT UPDATE (terminated_at, termination_reason)
                ON public.runtime_sessions TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.runtime_credential_retirements, public.runtime_recovery_receipts
                TO lighthouse_runtime;
        END IF;
    END $grant_runtime$""")


def downgrade() -> None:
    """Remove only empty new schema; never discard Runtime authority history."""
    for name in _TABLES:
        op.execute(f"DO $history$ BEGIN IF EXISTS (SELECT 1 FROM public.{name}) THEN "
                   "RAISE EXCEPTION 'Runtime authority history must be preserved'; END IF; END $history$")
    op.execute("""DO $history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.agent_runtimes WHERE fence_counter <> 0) THEN
            RAISE EXCEPTION 'Runtime fence history must be preserved';
        END IF;
    END $history$""")
    op.execute("""DO $history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.audit_events WHERE actor IN ('machine','runtime')
                   OR runtime_uid IS NOT NULL OR machine_uid IS NOT NULL OR authentication_key_uid IS NOT NULL
                   OR machine_certificate_uid IS NOT NULL OR association_uid IS NOT NULL
                   OR runtime_session_uid IS NOT NULL) THEN
            RAISE EXCEPTION 'Runtime audit history must be preserved';
        END IF;
    END $history$""")
    _registry_close_profile(expanded=False)
    _audit_attribution(expanded=False)
    for name in ("runtime_uid", "machine_uid", "authentication_key_uid",
                 "machine_certificate_uid", "association_uid", "runtime_session_uid"):
        op.drop_column("audit_events", name, schema="public")
    for key in ("fk_runtime_operation_original_challenge", "fk_runtime_operation_original_result"):
        op.drop_constraint(key, "runtime_authentication_operations", schema="public", type_="foreignkey")
    op.execute("DROP FUNCTION public.lighthouse_expire_runtime_verifiers()")
    for name in reversed(_TABLES):
        op.drop_table(name, schema="public")
    op.execute("DROP TRIGGER runtime_history_once ON public.agent_runtimes")
    op.execute("DROP FUNCTION public.runtime_authority_history_once()")
    op.drop_constraint("uq_registry_association_binding", "runtime_machine_associations",
                       schema="public", type_="unique")
    op.drop_constraint("uq_runtime_association_owner", "runtime_machine_associations",
                       schema="public", type_="unique")
    op.drop_column("agent_runtimes", "fence_counter", schema="public")
