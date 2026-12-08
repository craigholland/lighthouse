"""Guard repository participation and sanitize operational SQLAlchemy failures."""

from contextlib import contextmanager

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.database.sqlalchemy.transaction import StatementFailureCandidate, is_statement_failure


@contextmanager
def operation(session: Session):
    """Require an application-owned transaction; never begin or commit one here.

    Specific repositories translate their known constraint conflicts inside this
    boundary. Remaining driver failures become a non-secret application failure.
    """
    if not session.in_transaction():
        raise RuntimeError(error_messages.REPO_TXN_REQUIRED)
    try:
        yield
    except SQLAlchemyError as error:
        if is_statement_failure(error):
            raise StatementFailureCandidate() from None
        raise PersistenceError() from None
