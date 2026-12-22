"""Tests for MCP tool discovery and research orchestration."""
from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from clinical_engine.mcp_research_agent import (
    MCPResearchError,
    _parse_agent_action,
    run_mcp_research,
)


class FakeClientContext:
    def __init__(self, client):
        self.client = client

    async def __aenter__(self):
        return self.client

    async def __aexit__(self, exc_type, exc_value, traceback):
        return False


class TestMCPResearchAgent(unittest.TestCase):
    def test_parses_action_from_surrounding_model_prose(self):
        action = _parse_agent_action(
            'Tool selection:\n```json\n{"action":"call_tool","tool_id":"local::literature","arguments":{}}\n```'
        )
        self.assertEqual(action["action"], "call_tool")
        self.assertEqual(action["tool_id"], "local::literature")

    def test_discovers_and_calls_a_tool_then_synthesizes(self):
        local_tool = SimpleNamespace(
            name="search_biomedical_literature_tool",
            description="Search public biomedical papers.",
            input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
        )
        local_result = SimpleNamespace(
            is_error=False,
            structured_content={"source": "Europe PMC", "url": "https://europepmc.org/article"},
            content=[],
        )
        local_client = SimpleNamespace(
            list_tools=AsyncMock(return_value=[local_tool]),
            call_tool=AsyncMock(return_value=local_result),
        )
        client_context = FakeClientContext(local_client)
        remote_client = SimpleNamespace(
            list_tools=AsyncMock(return_value={
                "tools": [{
                    "server_id": "tavily",
                    "name": "tavily_search",
                    "description": "Search the public web.",
                    "input_schema": {"type": "object"},
                }],
            }),
        )
        responses = iter([
            '{"action":"call_tool","tool_id":"local::search_biomedical_literature_tool","arguments":{"query":"asthma inhalers"}}',
            '{"action":"final","answer":"Public evidence summary [Europe PMC](https://europepmc.org/article)."}',
        ])
        llm_call = lambda **_kwargs: next(responses)

        with patch("clinical_engine.mcp_research_agent.Client", return_value=client_context):
            result = asyncio.run(run_mcp_research(
                "Research asthma inhalers",
                object(),
                llm_call=llm_call,
                remote_client=remote_client,
            ))

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["tools_discovered"], 2)
        self.assertIn("Europe PMC", result["answer"])
        local_client.call_tool.assert_awaited_once_with(
            "search_biomedical_literature_tool",
            {"query": "asthma inhalers"},
        )

    def test_retries_once_when_model_returns_non_json(self):
        local_tool = SimpleNamespace(
            name="search_biomedical_literature_tool",
            description="Search public biomedical papers.",
            input_schema={"type": "object"},
        )
        local_result = SimpleNamespace(
            is_error=False,
            structured_content={"source": "Europe PMC"},
            content=[],
        )
        local_client = SimpleNamespace(
            list_tools=AsyncMock(return_value=[local_tool]),
            call_tool=AsyncMock(return_value=local_result),
        )
        client_context = FakeClientContext(local_client)
        remote_client = SimpleNamespace(list_tools=AsyncMock(return_value={"tools": []}))
        responses = iter([
            "I will search the biomedical literature for relevant evidence.",
            '{"action":"call_tool","tool_id":"local::search_biomedical_literature_tool","arguments":{"query":"asthma"}}',
            '{"action":"final","answer":"Evidence summary from Europe PMC."}',
        ])
        calls = []

        def llm_call(**kwargs):
            calls.append(kwargs)
            return next(responses)

        with patch("clinical_engine.mcp_research_agent.Client", return_value=client_context):
            result = asyncio.run(run_mcp_research(
                "Research asthma",
                object(),
                llm_call=llm_call,
                remote_client=remote_client,
            ))

        self.assertEqual(result["status"], "success")
        self.assertEqual(len(calls), 3)
        self.assertIn("valid JSON object", calls[1]["system_prompt"])
        local_client.call_tool.assert_awaited_once()

    def test_refuses_tool_id_not_discovered(self):
        local_client = SimpleNamespace(
            list_tools=AsyncMock(return_value=[]),
            call_tool=AsyncMock(),
        )
        client_context = FakeClientContext(local_client)
        remote_client = SimpleNamespace(list_tools=AsyncMock(return_value={"tools": []}))

        with patch("clinical_engine.mcp_research_agent.Client", return_value=client_context):
            with self.assertRaisesRegex(MCPResearchError, "No allowlisted research tools"):
                asyncio.run(run_mcp_research(
                    "general research question",
                    object(),
                    llm_call=lambda **_kwargs: "",
                    remote_client=remote_client,
                ))


if __name__ == "__main__":
    unittest.main()
