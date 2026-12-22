"""Outbound, allowlisted Streamable HTTP MCP clients for external evidence sources."""
from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import json
import logging
import os
import threading
import time
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

logger = logging.getLogger(__name__)

MAX_REMOTE_RESPONSE_BYTES = 100_000
DEFAULT_TIMEOUT_SECONDS = 15.0
CONNECT_TIMEOUT_SECONDS = 5.0

TAVILY_ALLOWED_TOOLS = frozenset({"tavily_search", "tavily_extract"})
HCLS_ALLOWED_TOOLS = {
    "clinical_trials": frozenset({
        "search_trials",
        "get_trial",
        "get_study_results",
        "get_adverse_events",
        "get_study_arms",
        "compare_trials",
        "summarize_endpoints",
        "search_investigators",
        "search_by_sponsor",
    }),
    "fda_safety": frozenset({
        "search_adverse_events",
        "search_device_events",
        "search_drug_recalls",
        "search_device_recalls",
        "get_510k",
        "get_device_classification",
    }),
    "drug_data": frozenset({
        "get_nadac_price",
        "search_nadac",
        "get_price_history",
        "compare_drug_prices",
        "get_part_d_spending",
        "get_state_utilization",
        "search_rebate_drugs",
    }),
    "pubmed": frozenset({
        "search_pubmed",
        "search_by_author",
        "get_article",
        "get_articles_batch",
        "advanced_search",
        "get_related_articles",
        "get_citing_articles",
        "get_article_links",
        "annotate_articles",
        "find_entity_id",
        "find_related_entities",
    }),
    "rxnorm": frozenset({
        "normalize_drug",
        "get_drug_info",
        "check_interactions",
        "get_drug_class",
        "get_drug_label",
        "search_drug_labels",
        "get_indications",
    }),
}


class RemoteMCPConfigurationError(ValueError):
    """Raised when remote MCP configuration is invalid or incomplete."""


class RemoteMCPError(RuntimeError):
    """Raised when a configured remote MCP server cannot fulfill a request."""


@dataclass(frozen=True)
class RemoteMCPServer:
    server_id: str
    label: str
    url: str
    auth_method: str
    allowed_tools: frozenset[str]
    audience: Optional[str] = None
    headers: Optional[Dict[str, str]] = None


def _validate_https_url(value: Any, *, field_name: str, mcp_path: bool = True) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RemoteMCPConfigurationError(f"{field_name} must be a non-empty HTTPS URL.")
    url = value.strip()
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise RemoteMCPConfigurationError(
            f"{field_name} must be HTTPS without credentials, query parameters, or fragments."
        )
    if mcp_path and parsed.path.rstrip("/") != "/mcp":
        raise RemoteMCPConfigurationError(f"{field_name} must point to the server's /mcp endpoint.")
    return url


def load_remote_mcp_servers(
    environ: Optional[Dict[str, str]] = None,
) -> Dict[str, RemoteMCPServer]:
    """Load Tavily defaults and explicitly configured Google Cloud Healthcare services."""
    env = environ if environ is not None else os.environ
    servers: Dict[str, RemoteMCPServer] = {}

    tavily_url = env.get("VOGUEVITAL_TAVILY_MCP_URL", "https://mcp.tavily.com/mcp/")
    if tavily_url.strip():
        tavily_url = _validate_https_url(
            tavily_url,
            field_name="VOGUEVITAL_TAVILY_MCP_URL",
        )
        api_key = env.get("VOGUEVITAL_TAVILY_API_KEY", "").strip()
        headers = (
            {"Authorization": f"Bearer {api_key}"}
            if api_key
            else {"X-Tavily-Access-Mode": "keyless"}
        )
        servers["tavily"] = RemoteMCPServer(
            server_id="tavily",
            label="Tavily Web Search",
            url=tavily_url,
            auth_method="api_key" if api_key else "keyless",
            allowed_tools=TAVILY_ALLOWED_TOOLS,
            headers=headers,
        )

    hcls_json = env.get("VOGUEVITAL_HCLS_MCP_SERVERS_JSON", "").strip()
    if not hcls_json:
        return servers
    try:
        hcls_config = json.loads(hcls_json)
    except json.JSONDecodeError as exc:
        raise RemoteMCPConfigurationError(
            "VOGUEVITAL_HCLS_MCP_SERVERS_JSON must be valid JSON."
        ) from exc
    if not isinstance(hcls_config, dict):
        raise RemoteMCPConfigurationError(
            "VOGUEVITAL_HCLS_MCP_SERVERS_JSON must be a JSON object."
        )

    for service, entry in hcls_config.items():
        if service not in HCLS_ALLOWED_TOOLS:
            raise RemoteMCPConfigurationError(
                f"Unsupported Google Cloud Healthcare service '{service}'."
            )
        if not isinstance(entry, dict):
            raise RemoteMCPConfigurationError(f"Configuration for HCLS '{service}' must be an object.")
        url = _validate_https_url(
            entry.get("url"),
            field_name=f"HCLS '{service}' url",
        )
        audience = entry.get("audience")
        if audience is None:
            parsed_url = urlsplit(url)
            audience = f"{parsed_url.scheme}://{parsed_url.netloc}"
        else:
            audience = _validate_https_url(
                audience,
                field_name=f"HCLS '{service}' audience",
                mcp_path=False,
            )

        configured_tools = entry.get("allowed_tools", sorted(HCLS_ALLOWED_TOOLS[service]))
        if (
            not isinstance(configured_tools, list)
            or any(not isinstance(tool, str) or not tool for tool in configured_tools)
        ):
            raise RemoteMCPConfigurationError(
                f"HCLS '{service}' allowed_tools must be a list of tool names."
            )
        allowed_tools = frozenset(configured_tools)
        unsupported = allowed_tools - HCLS_ALLOWED_TOOLS[service]
        if unsupported:
            raise RemoteMCPConfigurationError(
                f"HCLS '{service}' contains unsupported or non-allowlisted tools: "
                f"{', '.join(sorted(unsupported))}."
            )

        server_id = f"hcls_{service}"
        servers[server_id] = RemoteMCPServer(
            server_id=server_id,
            label=f"Google Cloud Healthcare — {service.replace('_', ' ').title()}",
            url=url,
            auth_method="google_cloud_run",
            allowed_tools=allowed_tools,
            audience=audience,
        )
    return servers


_id_token_lock = threading.Lock()
_id_token_cache: Dict[str, tuple[str, float]] = {}


def _fetch_cloud_run_id_token(audience: str) -> str:
    now = time.time()
    with _id_token_lock:
        cached = _id_token_cache.get(audience)
        if cached and cached[1] > now + 60:
            return cached[0]

    try:
        from google.auth.transport.requests import Request
        from google.auth.exceptions import GoogleAuthError
        from google.oauth2.id_token import fetch_id_token
    except ImportError as exc:
        raise RemoteMCPConfigurationError(
            "Cloud Run IAM connections require the google-auth dependency."
        ) from exc

    try:
        token = fetch_id_token(Request(), audience)
    except (GoogleAuthError, OSError, ValueError) as exc:
        raise RemoteMCPError("Could not obtain a Google Cloud Run identity token.") from exc
    expires_at = _jwt_expiration(token)
    with _id_token_lock:
        _id_token_cache[audience] = (token, expires_at)
    return token


def _jwt_expiration(token: str) -> float:
    try:
        encoded_claims = token.split(".")[1]
        encoded_claims += "=" * (-len(encoded_claims) % 4)
        claims = json.loads(base64.urlsafe_b64decode(encoded_claims))
        expiration = float(claims["exp"])
    except (IndexError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return time.time() + 300
    return expiration


class RemoteMCPClient:
    """Connect only to explicitly configured servers and invoke allowlisted read tools."""

    def __init__(
        self,
        servers: Optional[Dict[str, RemoteMCPServer]] = None,
    ) -> None:
        self._servers = servers

    def configured_servers(self) -> Dict[str, RemoteMCPServer]:
        return self._servers if self._servers is not None else load_remote_mcp_servers()

    async def list_tools(self) -> Dict[str, Any]:
        servers = self.configured_servers()
        outcomes = await asyncio.gather(
            *(self._list_server_tools(server) for server in servers.values())
        )
        tools = [
            tool
            for outcome in outcomes
            for tool in outcome["tools"]
        ]
        return {
            "status": "success" if all(item["status"] == "connected" for item in outcomes) else "partial",
            "servers": outcomes,
            "tools": tools,
            "trust_notice": (
                "External MCP results are unverified third-party content. "
                "Do not send identifiable patient information."
            ),
        }

    async def call_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not isinstance(arguments, dict):
            raise RemoteMCPConfigurationError("Remote tool arguments must be a JSON object.")
        server = self.configured_servers().get(server_id)
        if server is None:
            raise RemoteMCPConfigurationError(f"Remote MCP server '{server_id}' is not configured.")
        if tool_name not in server.allowed_tools:
            raise RemoteMCPConfigurationError(
                f"Tool '{tool_name}' is not allowlisted for server '{server_id}'."
            )

        async def invoke(session: ClientSession) -> Dict[str, Any]:
            result = await session.call_tool(tool_name, arguments)
            if result.is_error is True:
                raise RemoteMCPError(
                    f"Remote tool '{tool_name}' on '{server_id}' returned an error."
                )
            payload = result.model_dump(mode="json", by_alias=True, exclude_none=True)
            size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            if size > MAX_REMOTE_RESPONSE_BYTES:
                raise RemoteMCPError(
                    f"Remote tool response exceeded the {MAX_REMOTE_RESPONSE_BYTES}-byte limit."
                )
            return {
                "server_id": server_id,
                "tool": tool_name,
                "result": payload,
                "trust_notice": "Unverified third-party content; independently review before clinical use.",
            }

        return await self._with_session(server, invoke)

    async def _list_server_tools(self, server: RemoteMCPServer) -> Dict[str, Any]:
        async def list_tools(session: ClientSession) -> Dict[str, Any]:
            result = await session.list_tools()
            advertised = []
            for tool in result.tools:
                if tool.name not in server.allowed_tools:
                    continue
                advertised.append({
                    "server_id": server.server_id,
                    "server_label": server.label,
                    "name": tool.name,
                    "description": tool.description or "",
                    "input_schema": tool.input_schema,
                })
            return {"status": "connected", "tools": advertised}

        try:
            outcome = await self._with_session(server, list_tools)
            return {
                "server_id": server.server_id,
                "label": server.label,
                "url": server.url,
                **outcome,
            }
        except RemoteMCPError as exc:
            logger.warning("Remote MCP tool discovery failed for %s: %s", server.server_id, exc)
            return {
                "server_id": server.server_id,
                "label": server.label,
                "url": server.url,
                "status": "unavailable",
                "error": str(exc),
                "tools": [],
            }

    async def _with_session(
        self,
        server: RemoteMCPServer,
        action: Any,
    ) -> Any:
        headers = dict(server.headers or {})
        if server.auth_method == "google_cloud_run":
            if not server.audience:
                raise RemoteMCPConfigurationError(
                    f"Remote MCP server '{server.server_id}' has no Cloud Run audience."
                )
            try:
                headers["Authorization"] = (
                    f"Bearer {await asyncio.to_thread(_fetch_cloud_run_id_token, server.audience)}"
                )
            except (RemoteMCPConfigurationError, RemoteMCPError):
                raise

        try:
            timeout = float(os.environ.get("VOGUEVITAL_REMOTE_MCP_TIMEOUT_SECONDS", "15"))
        except ValueError as exc:
            raise RemoteMCPConfigurationError(
                "VOGUEVITAL_REMOTE_MCP_TIMEOUT_SECONDS must be numeric."
            ) from exc
        if not 1 <= timeout <= 60:
            raise RemoteMCPConfigurationError(
                "VOGUEVITAL_REMOTE_MCP_TIMEOUT_SECONDS must be between 1 and 60."
            )

        try:
            async with httpx2.AsyncClient(
                headers=headers,
                timeout=httpx2.Timeout(timeout, connect=CONNECT_TIMEOUT_SECONDS),
            ) as http_client:
                async with streamable_http_client(
                    server.url,
                    http_client=http_client,
                ) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        return await action(session)
        except RemoteMCPConfigurationError:
            raise
        except RemoteMCPError:
            raise
        except (
            httpx2.HTTPError,
            MCPError,
            OSError,
            asyncio.TimeoutError,
            ExceptionGroup,
        ) as exc:
            raise RemoteMCPError(
                f"Remote MCP server '{server.server_id}' failed ({type(exc).__name__})."
            ) from exc

    def list_tools_sync(self) -> Dict[str, Any]:
        return asyncio.run(self.list_tools())

    def call_tool_sync(
        self,
        server_id: str,
        tool_name: str,
        arguments: Dict[str, Any],
    ) -> Dict[str, Any]:
        return asyncio.run(self.call_tool(server_id, tool_name, arguments))


remote_mcp_client = RemoteMCPClient()

__all__ = [
    "RemoteMCPClient",
    "RemoteMCPConfigurationError",
    "RemoteMCPError",
    "RemoteMCPServer",
    "load_remote_mcp_servers",
    "remote_mcp_client",
]
