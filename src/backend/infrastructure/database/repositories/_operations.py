"""Guard repository participation and sanitize operational SQLAlchemy failures."""

from contextlib import contextmanager

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.persistence import PersistenceError


@contextmanager
def operation(session: Session):
    """Require an application-owned transaction; never begin or commit one here.

    Specific repositories translate their known constraint conflicts inside this
    boundary. Remaining driver failures become a non-secret application failure.
    """
    if not session.in_transaction():
        raise RuntimeError(error_messages.REPOSITORY_ACCESS_REQUIRES_AN_EXPLICIT_TRANSACTION)
    try:
        yield
    except SQLAlchemyError:
        raise PersistenceError() from None
