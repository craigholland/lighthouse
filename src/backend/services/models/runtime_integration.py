"""Validate the Owner-selected public Runtime integration without local references."""

from typing import Annotated

from pydantic import AwareDatetime, Field, ValidationInfo, field_validator

from src.backend.domain.runtime_integration import RuntimeIntegrationBinding, RuntimeIntegrationSelection
from src.backend.services.models.runtime_sessions import ProtocolModel, Uid

_BoundedLabel = Annotated[str, Field(strict=True, min_length=1, max_length=96)]
_OpaqueContext = Annotated[str, Field(strict=True, min_length=1, max_length=256)]
_Digest = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")]


class RuntimeIntegrationSelectionInput(ProtocolModel):
    """Allow only public provider, schema, configuration, and exact context selectors."""

    adapter_id: _BoundedLabel
    adapter_version: _BoundedLabel
    protocol_profile_digest: _Digest
    configuration_fingerprint: _Digest
    environment_uid: Uid
    context_id: _OpaqueContext

    @field_validator("adapter_id", "adapter_version", "context_id")
    @classmethod
    def bounded_public_text(cls, value: str, info: ValidationInfo) -> str:
        """Reject control text and keep bounds consistent with PostgreSQL byte limits."""
        maximum = 256 if info.field_name == "context_id" else 96
        if not value.isprintable() or not value.strip():
            raise ValueError("Invalid public integration selector")
        if len(value.encode("utf-8")) > maximum:
            raise ValueError("Integration selector exceeds its byte bound")
        return value

    def native(self) -> RuntimeIntegrationSelection:
        """Translate the validated public selection to its native immutable value."""
        return RuntimeIntegrationSelection(
            self.adapter_id, self.adapter_version, self.protocol_profile_digest,
            self.configuration_fingerprint, self.environment_uid, self.context_id,
        )


class BindRuntimeIntegration(ProtocolModel):
    """Compare against the exact seen revision; null means no current binding."""

    expected_integration_uid: Uid | None
    selection: RuntimeIntegrationSelectionInput


class RuntimeIntegrationView(ProtocolModel):
    """Return exact immutable public identity and the observed one-way closure."""

    uid: Uid
    runtime_uid: Uid
    agent_uid: Uid
    owner_operation_uid: Uid
    selection: RuntimeIntegrationSelectionInput
    bound_at: AwareDatetime
    closed_at: AwareDatetime | None

    @classmethod
    def from_native(cls, value: RuntimeIntegrationBinding) -> RuntimeIntegrationView:
        """Validate the public repository projection before completing the Owner receipt."""
        return cls.model_validate(value)
