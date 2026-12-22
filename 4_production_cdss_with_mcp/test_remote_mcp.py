"""Focused tests for outbound remote MCP configuration and tool safety."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from mcp.types import CallToolResult

import clinical_engine.remote_mcp as remote_mcp_module
from clinical_engine.remote_mcp import (
    RemoteMCPClient,
    RemoteMCPConfigurationError,
    RemoteMCPError,
    load_remote_mcp_servers,
)


class TestRemoteMCPConfiguration(unittest.TestCase):
    def test_tavily_defaults_to_keyless_read_tools(self):
        servers = load_remote_mcp_servers({})
        tavily = servers["tavily"]
        self.assertEqual(tavily.url, "https://mcp.tavily.com/mcp/")
        self.assertEqual(tavily.auth_method, "keyless")
        self.assertEqual(tavily.headers, {"X-Tavily-Access-Mode": "keyless"})
        self.assertEqual(tavily.allowed_tools, {"tavily_search", "tavily_extract"})

    def test_tavily_api_key_is_kept_in_server_headers(self):
        server = load_remote_mcp_servers({"VOGUEVITAL_TAVILY_API_KEY": "test-key"})["tavily"]
        self.assertEqual(server.auth_method, "api_key")
        self.assertEqual(server.headers, {"Authorization": "Bearer test-key"})

    def test_hcls_services_require_https_and_allowlisted_tools(self):
        servers = load_remote_mcp_servers({
            "VOGUEVITAL_HCLS_MCP_SERVERS_JSON": json.dumps({
                "pubmed": {
                    "url": "https://pubmed-example.run.app/mcp",
                    "allowed_tools": ["search_pubmed"],
                },
            }),
        })
        server = servers["hcls_pubmed"]
        self.assertEqual(server.auth_method, "google_cloud_run")
        self.assertEqual(server.audience, "https://pubmed-example.run.app")
        self.assertEqual(server.allowed_tools, {"search_pubmed"})

        invalid_configs = (
            {"unknown": {"url": "https://service.run.app/mcp"}},
            {"pubmed": {"url": "http://service.run.app/mcp"}},
            {"pubmed": {
                "url": "https://service.run.app/mcp",
                "allowed_tools": ["paid_bigquery_tool"],
            }},
        )
        for config in invalid_configs:
            with self.subTest(config=config), self.assertRaises(RemoteMCPConfigurationError):
                load_remote_mcp_servers({
                    "VOGUEVITAL_HCLS_MCP_SERVERS_JSON": json.dumps(config),
                })

    def test_call_rejects_non_allowlisted_tool_without_connecting(self):
        client = RemoteMCPClient(load_remote_mcp_servers({}))
        with patch.object(client, "_with_session", new=AsyncMock()) as connect:
            with self.assertRaises(RemoteMCPConfigurationError):
                asyncio.run(client.call_tool("tavily", "unlisted_tool", {}))
        connect.assert_not_awaited()

    def test_discovery_returns_only_allowlisted_tools(self):
        client = RemoteMCPClient(load_remote_mcp_servers({}))
        fake_session = SimpleNamespace(
            list_tools=AsyncMock(return_value=SimpleNamespace(tools=[
                SimpleNamespace(name="tavily_search", description="Search", input_schema={"type": "object"}),
                SimpleNamespace(name="unexpected_tool", description="Not allowed", input_schema={}),
            ])),
        )

        async def run_action(server, action):
            self.assertEqual(server.server_id, "tavily")
            return await action(fake_session)

        with patch.object(client, "_with_session", new=AsyncMock(side_effect=run_action)):
            catalog = asyncio.run(client.list_tools())

        self.assertEqual([tool["name"] for tool in catalog["tools"]], ["tavily_search"])
        self.assertEqual(catalog["status"], "success")
        self.assertEqual(catalog["servers"][0]["status"], "connected")

    def test_remote_tool_error_is_not_returned_as_success(self):
        client = RemoteMCPClient(load_remote_mcp_servers({}))
        error_result = CallToolResult(content=[], is_error=True)
        fake_session = SimpleNamespace(call_tool=AsyncMock(return_value=error_result))

        async def run_action(server, action):
            self.assertEqual(server.server_id, "tavily")
            return await action(fake_session)

        with patch.object(client, "_with_session", new=AsyncMock(side_effect=run_action)):
            with self.assertRaises(RemoteMCPError):
                asyncio.run(client.call_tool("tavily", "tavily_search", {"query": "general"}))

    def test_streamable_http_transport_uses_two_streams(self):
        client = RemoteMCPClient(load_remote_mcp_servers({}))
        server = client.configured_servers()["tavily"]
        read_stream, write_stream = object(), object()
        fake_session = SimpleNamespace(initialize=AsyncMock())

        @asynccontextmanager
        async def fake_http_client_context():
            yield object()

        @asynccontextmanager
        async def fake_streamable_http_client(url, *, http_client):
            self.assertEqual(url, server.url)
            self.assertIsNotNone(http_client)
            yield read_stream, write_stream

        @asynccontextmanager
        async def fake_client_session(received_read_stream, received_write_stream):
            self.assertIs(received_read_stream, read_stream)
            self.assertIs(received_write_stream, write_stream)
            yield fake_session

        async def read_from_session(session):
            self.assertIs(session, fake_session)
            return {"status": "connected"}

        with (
            patch.object(
                remote_mcp_module.httpx2,
                "AsyncClient",
                return_value=fake_http_client_context(),
            ),
            patch.object(
                remote_mcp_module,
                "streamable_http_client",
                fake_streamable_http_client,
            ),
            patch.object(
                remote_mcp_module,
                "ClientSession",
                side_effect=fake_client_session,
            ),
        ):
            result = asyncio.run(client._with_session(server, read_from_session))

        self.assertEqual(result, {"status": "connected"})
        fake_session.initialize.assert_awaited_once()

    def test_mcp_proxy_requires_explicit_no_phi_confirmation(self):
        from server import mcp

        with self.assertRaisesRegex(Exception, "confirm_no_phi"):
            asyncio.run(mcp.call_tool(
                "call_external_mcp_tool_tool",
                {
                    "server_id": "tavily",
                    "tool_name": "tavily_search",
                    "arguments_json": '{"query":"guidelines"}',
                },
            ))

        with patch(
            "server.remote_mcp_client.call_tool",
            new=AsyncMock(return_value={"result": "ok"}),
        ) as remote_call:
            result = asyncio.run(mcp.call_tool(
                "call_external_mcp_tool_tool",
                {
                    "server_id": "tavily",
                    "tool_name": "tavily_search",
                    "arguments_json": '{"query":"general guidelines"}',
                    "confirm_no_phi": True,
                },
            ))
        self.assertFalse(result.is_error)
        remote_call.assert_awaited_once_with(
            "tavily",
            "tavily_search",
            {"query": "general guidelines"},
        )


if __name__ == "__main__":
    unittest.main()
