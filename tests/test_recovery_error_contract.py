"""Pin the conservative native recovery boundary without driver dependencies."""

import unittest

from src.backend.domain.errors import messages
from src.backend.domain.errors.messaging import SubmissionUncertainError
from src.backend.domain.errors.persistence import PersistenceError


class RecoveryErrorContractTests(unittest.TestCase):
    """Keep authority recovery distinct from knowledge of one mutation's outcome."""

    def test_unknown_commit_cannot_claim_no_reconciliation(self):
        """Even a mistaken caller override cannot waive uncertain-commit recovery."""
        self.assertTrue(PersistenceError().requires_reconciliation)
        statement = PersistenceError(requires_reconciliation=False)
        self.assertFalse(statement.requires_reconciliation)
        self.assertFalse(statement.outcome_unknown)
        uncertain = PersistenceError(outcome_unknown=True, requires_reconciliation=False)
        self.assertTrue(uncertain.requires_reconciliation)
        self.assertTrue(uncertain.outcome_unknown)
        self.assertEqual(str(uncertain), messages.PERSISTENCE_UNCONFIRMED)

    def test_submit_uncertainty_exposes_only_the_existing_public_reason(self):
        """A transport-independent failure carries no SQL, credentials or payload."""
        error = SubmissionUncertainError()
        self.assertEqual(str(error), messages.COMM_UNCONFIRMED)
        self.assertEqual(error.__dict__, {})
