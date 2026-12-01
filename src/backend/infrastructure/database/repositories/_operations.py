"""Guard repository participation and sanitize operational SQLAlchemy failures."""

from contextlib import contextmanager

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.backend.domain.errors.persistence import PersistenceError


@contextmanager
def operation(session: Session):
    """Require an application-owned transaction; never begin or commit one here.

    Specific repositories translate their known constraint conflicts inside this
    boundary. Remaining driver failures become a non-secret application failure.
    """
    if not session.in_transaction():
        raise RuntimeError("Repository access requires an explicit transaction")
    try:
        yield
    except SQLAlchemyError:
        raise PersistenceError() from None
