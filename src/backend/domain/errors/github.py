"""Application failures for GitHub authorization and protected credential retention."""



class ProviderError(Exception):
    """A classified provider failure; never include a raw response or secret."""

    def __init__(self, kind: str, retry_after: int = 0):
        super().__init__(kind)
        self.kind = kind
        self.retry_after = retry_after


class CredentialError(Exception):
    """Protected credential storage failed; no plaintext fallback exists."""


class FlowError(Exception):
    """A public, classified application outcome translated at the HTTP boundary."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
