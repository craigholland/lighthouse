"""Check the host confirmation wire boundary without claiming Node acceptance."""

import asyncio
from types import SimpleNamespace
import unittest
from uuid import uuid4

from lighthouse.node.messaging.v1 import messaging_pb2 as wire
from mcp.types import CallToolRequestParams, PaginatedRequestParams

from src.backend.services.api.communication_tools import install_tools


class DeliveryConfirmationContractTests(unittest.TestCase):
    """Keep host delivery evidence distinct from Agent consumption tools."""

    def test_confirmation_cannot_select_runtime_authority_or_read_milestone(self):
        """The additive RPC identifies one prior attempt; authority stays derived."""
        method = wire.DESCRIPTOR.services_by_name["RuntimeMessagingService"].methods_by_name["ConfirmDelivery"]
        self.assertEqual(method.input_type.full_name, wire.ConfirmDeliveryRequest.DESCRIPTOR.full_name)
        self.assertEqual(method.output_type.full_name, wire.ConfirmDeliveryResponse.DESCRIPTOR.full_name)
        request = wire.ConfirmDeliveryRequest(message_uid=str(uuid4()), correlation_uid=str(uuid4()))
        self.assertEqual({f.name for f in request.DESCRIPTOR.fields}, {"message_uid", "correlation_uid"})
        self.assertEqual(wire.ConfirmDeliveryRequest.FromString(request.SerializeToString()), request)
        self.assertIn("Acknowledge", wire.DESCRIPTOR.services_by_name["RuntimeMessagingService"].methods_by_name)
        self.assertTrue(wire.AcknowledgeRequest(milestone=1).HasField("milestone"))

    def test_model_catalog_and_dispatch_cannot_invoke_host_confirmation(self):
        """Exercise the actual installed MCP handlers, including hidden-tool refusal."""
        handlers, calls = {}, []

        async def execute(method, request):
            calls.append((method, request))
            return wire.AcknowledgeResponse()

        install_tools(SimpleNamespace(add_request_handler=lambda name, params, handler: handlers.update({name: handler})), execute)

        async def exercise():
            catalog = await handlers["tools/list"](None, PaginatedRequestParams())
            self.assertEqual(len(catalog.tools), 6)
            self.assertNotIn("lighthouse_confirm_delivery", {tool.name for tool in catalog.tools})
            denied = await handlers["tools/call"](None, CallToolRequestParams(
                name="lighthouse_confirm_delivery", arguments={"message_uid": str(uuid4()), "correlation_uid": str(uuid4())},
            ))
            self.assertTrue(denied.is_error)
            self.assertEqual(calls, [])
            await handlers["tools/call"](None, CallToolRequestParams(
                name="lighthouse_acknowledge_read", arguments={"message_uid": str(uuid4()), "correlation_uid": str(uuid4())},
            ))
            self.assertEqual(calls[0][0], "Acknowledge")
            self.assertEqual(calls[0][1].milestone, 1)

        asyncio.run(exercise())
