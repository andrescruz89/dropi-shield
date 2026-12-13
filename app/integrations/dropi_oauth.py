"""Gestión OAuth y sesión MCP con Dropi (compatible con MCP Python SDK v1 y v2)."""

import asyncio
import inspect
import json
import os
import webbrowser
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider, TokenStorage
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken
from pydantic import AnyUrl

from app.config import DROPI_MCP_URL, REDIRECT_URI, TOKEN_FILE

try:
    import httpx2 as mcp_httpx
except ImportError:
    import httpx as mcp_httpx

try:
    from mcp.client.auth import AuthorizationCodeResult
except ImportError:
    AuthorizationCodeResult = None


class FileTokenStorage(TokenStorage):
    def __init__(self, filepath: str):
        self.filepath = filepath

    def _read(self) -> dict:
        if not os.path.exists(self.filepath):
            return {}
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _write(self, data: dict) -> None:
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    async def get_tokens(self) -> OAuthToken | None:
        data = self._read().get("tokens")
        return OAuthToken.model_validate(data) if data else None

    async def set_tokens(self, tokens: OAuthToken) -> None:
        data = self._read()
        data["tokens"] = tokens.model_dump(mode="json")
        self._write(data)

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        data = self._read().get("client_info")
        return OAuthClientInformationFull.model_validate(data) if data else None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        data = self._read()
        data["client_info"] = client_info.model_dump(mode="json")
        self._write(data)


class ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True


async def redirect_handler(auth_url: str) -> None:
    print(f"\n[OAUTH DROPI] Abriendo navegador para autorizar: {auth_url}\n")
    webbrowser.open(auth_url)


async def callback_handler():
    result = {"code": None, "state": None, "iss": None, "error": None}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return

            params = parse_qs(parsed.query)
            result["code"] = params.get("code", [None])[0]
            result["state"] = params.get("state", [None])[0]
            result["iss"] = params.get("iss", [None])[0]
            result["error"] = params.get("error", [None])[0]

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if result["error"]:
                title = "❌ Autorización no completada"
                message = "No se pudo autorizar Dropi. Vuelve al Dashboard para revisar el error."
                title_color = "#fb7185"
            else:
                title = "✅ Autorización recibida"
                message = "Vuelve al Dashboard; la conexión se confirmará automáticamente."
                title_color = "#34d399"
            html = (
                "<html><body style='font-family:sans-serif;background:#0f172a;color:#f8fafc;"
                "display:flex;align-items:center;justify-content:center;height:100vh;margin:0'>"
                "<div style='text-align:center;padding:24px;border:1px solid #334155;border-radius:12px'>"
                f"<h2 style='color:{title_color}'>{title}</h2>"
                f"<p>{message}</p>"
                "</div></body></html>"
            )
            self.wfile.write(html.encode("utf-8"))

        def log_message(self, format, *args):
            pass

    def wait_for_oauth_code():
        server = ReusableHTTPServer(("localhost", 8765), CallbackHandler)
        server.timeout = 300
        try:
            while result["code"] is None and result["error"] is None:
                server.handle_request()
        finally:
            server.server_close()

    await asyncio.to_thread(wait_for_oauth_code)

    if result["error"]:
        raise RuntimeError(f"Dropi rechazó la autorización OAuth: {result['error']}")
    if not result["code"]:
        raise RuntimeError("Tiempo de espera agotado esperando la autorización OAuth de Dropi.")

    if AuthorizationCodeResult is not None:
        return AuthorizationCodeResult(code=result["code"], state=result["state"], iss=result["iss"])
    return result["code"], result["state"]


def get_oauth_provider() -> OAuthClientProvider:
    return OAuthClientProvider(
        server_url=DROPI_MCP_URL,
        client_metadata=OAuthClientMetadata(
            client_name="Dropi Store Copilot",
            redirect_uris=[AnyUrl(REDIRECT_URI)],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
        ),
        storage=FileTokenStorage(TOKEN_FILE),
        redirect_handler=redirect_handler,
        callback_handler=callback_handler,
    )


@asynccontextmanager
async def open_dropi_mcp_session():
    """Abre sesión MCP con Dropi soportando tanto MCP Python SDK v2 como v1."""
    oauth_auth = get_oauth_provider()
    sig = inspect.signature(streamable_http_client)

    if "http_client" in sig.parameters:
        timeout = mcp_httpx.Timeout(300.0, read=300.0)
        async with mcp_httpx.AsyncClient(auth=oauth_auth, timeout=timeout) as http_client:
            async with streamable_http_client(DROPI_MCP_URL, http_client=http_client) as streams:
                read_stream, write_stream = streams
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session
    else:
        async with streamable_http_client(DROPI_MCP_URL, auth=oauth_auth) as streams:
            read_stream, write_stream = streams
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session
