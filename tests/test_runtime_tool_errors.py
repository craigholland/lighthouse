"""Check sanitized Node tool outcomes shared by Codex, Claude and Dot."""

import unittest

import grpc

from src.backend.domain.errors import messages
from src.backend.infrastructure.adapters.runtime_tool_errors import tool_failure


class NodeFailure(grpc.RpcError):
    """Supply only synthetic transport evidence, never a provider response."""

    def __init__(self, code, detail="private diagnostic", metadata=()):
        self._code, self._detail, self._metadata = code, detail, metadata

    def code(self):
        return self._code

    def details(self):
        return self._detail

    def trailing_metadata(self):
        return self._metadata


class RuntimeToolErrors(unittest.TestCase):
    def test_only_supported_size_evidence_labels_a_read_as_oversized(self):
        for detail in (messages.RESP_EXCEED_LIMIT, messages.HISTORY_RESP_EXCEED_LIMIT):
            with self.subTest(detail=detail):
                self.assertEqual(tool_failure("GetConversation", NodeFailure(grpc.StatusCode.RESOURCE_EXHAUSTED, detail)),
                                 {"error": messages.HISTORY_RESP_EXCEED_LIMIT})
        for detail in (messages.RPC_CAPACITY_LIMIT, "private diagnostic"):
            result = tool_failure("GetConversation", NodeFailure(grpc.StatusCode.RESOURCE_EXHAUSTED, detail))
            self.assertEqual(result, {"error": messages.COMM_UNCONFIRMED, "outcome_unknown": False})

    def test_definite_rejection_and_uncertain_submit_have_distinct_outcomes(self):
        self.assertEqual(tool_failure("SubmitMessage", NodeFailure(grpc.StatusCode.ALREADY_EXISTS)),
                         {"error": messages.MSG_UID_CONFLICT_RESP})
        for code in (grpc.StatusCode.PERMISSION_DENIED, grpc.StatusCode.INVALID_ARGUMENT,
                     grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.NOT_FOUND):
            self.assertFalse(tool_failure("SubmitMessage", NodeFailure(code))["outcome_unknown"])
        self.assertFalse(tool_failure("SubmitMessage", NodeFailure(
            grpc.StatusCode.RESOURCE_EXHAUSTED, messages.RPC_CAPACITY_LIMIT))["outcome_unknown"])
        for code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.CANCELLED,
                     grpc.StatusCode.UNKNOWN, grpc.StatusCode.INTERNAL, grpc.StatusCode.RESOURCE_EXHAUSTED):
            with self.subTest(code=code):
                result = tool_failure("SubmitMessage", NodeFailure(code))
                self.assertEqual(result, {"error": messages.COMM_UNCONFIRMED, "outcome_unknown": True})
        self.assertTrue(tool_failure("SubmitMessage", NodeFailure(
            grpc.StatusCode.RESOURCE_EXHAUSTED, messages.RESP_EXCEED_LIMIT))["outcome_unknown"])

    def test_explicit_uncertainty_wins_over_a_rejection_classification(self):
        result = tool_failure("SubmitMessage", NodeFailure(grpc.StatusCode.ALREADY_EXISTS,
            metadata=(("lighthouse-outcome-unknown", "true"),)))
        self.assertEqual(result, {"error": messages.COMM_UNCONFIRMED, "outcome_unknown": True})
