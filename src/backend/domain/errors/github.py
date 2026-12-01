"""Own shared GitHub authorization failure vocabulary without provider dependencies.

Errors carry classifications rather than raw responses or credential values.
Services and outer delivery code decide recovery and public translation.
"""



class ProviderError(Exception):
    """A classified provider failure, pending outcome or backoff instruction.

    Attributes:
        kind: Application classification used by polling and HTTP translation.
        retry_after: Suggested delay in seconds; zero means no supplied delay.

    This includes expected pending/slow-down outcomes as well as denial, malformed
    evidence, revocation and outages. It must not contain raw secret payloads.
    """

    def __init__(self, kind: str, retry_after: int = 0):
        """Retain a caller-supplied classification and retry hint without validation.

        Args:
            kind: Safe classification also used as the exception message.
            retry_after: Backoff hint in seconds, interpreted by the consumer.
        """
        super().__init__(kind)
        self.kind = kind
        self.retry_after = retry_after


class CredentialError(Exception):
    """Protected credential access, validation or retention could not be confirmed.

    Adapters use this for unavailable stores, invalid targets/blobs and native
    read/write/delete failures. It differs from a provider denial and never
    licenses a plaintext fallback. A failure does not prove a write had no effect.
    """


class FlowError(Exception):
    """A classified authorization or registration precondition/outcome.

    Attributes:
        code: Safe application code translated into a curated public response.

    Examples include inactive attempts, invalid candidates, changed identity and
    uncertain persistence. It carries no raw provider or storage exception.
    """

    def __init__(self, code: str):
        """Retain the caller's public classification as code and message.

        Args:
            code: Application outcome identifier; no validation is performed here.
        """
        super().__init__(code)
        self.code = code
