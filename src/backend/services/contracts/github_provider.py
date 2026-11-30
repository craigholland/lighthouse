"""Define external authorization capabilities consumed by application services."""

from typing import Protocol

from src.backend.domain.github.authorization import DeviceGrant, GithubTokens
from src.backend.domain.github.identity import GithubApp, GithubOwner, GithubUser


class GithubProvider(Protocol):
    """Application-owned device/user/installation capability implemented by adapters.

    Values use domain vocabulary; HTTP payload translation belongs to infrastructure.
    Expected pending, denial, invalid evidence, revocation, outage and backoff
    outcomes are classified as ProviderError. Calls may perform network I/O; the
    consumer owns workflow timing and handles cancellation/late results. The
    capability does not create Apps, manage installation tokens or mutate repos.
    """

    def application(self) -> GithubApp:
        """Return the App identity verified against public client/slug configuration.

        Raises:
            ProviderError: Configuration or provider evidence cannot be verified.
        """
        ...
    def begin(self) -> DeviceGrant:
        """Request a device grant containing private exchange and human verification data.

        Returns:
            Provider lifetime and minimum polling interval in seconds with the grant.

        This initiates provider authorization but neither polls nor registers an owner.
        """
        ...
    def exchange(self, device_code: str) -> GithubTokens:
        """Exchange a backend-held device code for an expiring token pair.

        Args:
            device_code: Private grant credential, never supplied as public UI state.

        Raises:
            ProviderError: Pending/slow-down or a classified failure; consumers must
                honor retry hints rather than repeatedly exchange without delay.
        """
        ...
    def refresh(self, refresh_token: str) -> GithubTokens:
        """Rotate a device-originated refresh credential without an App secret.

        Args:
            refresh_token: Backend-held current refresh credential.

        Returns:
            Replacement access/refresh pair that must be protected before success.

        Refresh may consume the old pair; a lost response is not safely retryable by
        assuming the old refresh credential is still valid.
        """
        ...
    def user(self, access_token: str) -> GithubUser:
        """Read the actual identity associated with an access token.

        Returns:
            Stable numeric authorizing-user identity and observed login.

        This identity does not itself identify or authorize a repository owner.
        """
        ...
    def owners(self, access_token: str, app_id: int) -> tuple[GithubOwner, ...]:
        """Discover eligible installation owners for the verified App and user token.

        Args:
            access_token: Authorized user's backend-held credential.
            app_id: Verified App identity whose accessible installations are relevant.

        Returns:
            A tuple of eligible owner values; empty is a successful no-installation
            result. No business ordering guarantee is supplied.

        Implementations paginate or fail visibly instead of silently truncating.
        Public searches and organization membership alone are not eligibility evidence.
        """
        ...
