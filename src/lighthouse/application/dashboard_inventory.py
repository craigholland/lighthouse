"""Public, typed GitHub dashboard observations; no provider or HTTP types."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Collection(StrEnum):
    ISSUES = "issues"
    PULLS = "pulls"
    MERGED = "merged"


@dataclass(frozen=True)
class Resource:
    """An observed Issue or PR reduced to safe display fields."""

    number: int
    title: str
    url: str
    open: bool
    draft: bool = False
    head: str | None = None
    merged_at: datetime | None = None
    issue: int | None = None
    author: int | None = None
    base: str | None = None
    blocked: bool | None = None


@dataclass(frozen=True)
class ResourceList:
    """Snapshots describe exactly the traversed collection and its completeness."""

    observed: datetime
    complete: bool
    resources: tuple[Resource, ...]
    scope: str
    stale: bool = False


@dataclass(frozen=True)
class IntegrationCurrency:
    """Remote branch observation compared with a trusted local definition when possible."""

    observed: datetime
    revision: str
    state: str
    stale: bool = False


@dataclass(frozen=True)
class InventoryView:
    """Each collection is independently successful, partial or unavailable."""

    issues: ResourceList | None = None
    pulls: ResourceList | None = None
    merged: ResourceList | None = None
    currency: IntegrationCurrency | None = None
    error: str | None = None


@dataclass(frozen=True)
class Review:
    """Attributed review metadata; no bodies or raw provider records."""

    number: int
    actor: int
    login: str | None
    head: str
    verdict: str
    current: bool
    url: str
    submitted: datetime


@dataclass(frozen=True)
class Inspection:
    """One observed resource and qualified evidence, never a workflow instruction."""

    resource: Resource
    observed: datetime
    association: str
    review_state: str
    reviews: tuple[Review, ...] = ()
    stale: bool = False
