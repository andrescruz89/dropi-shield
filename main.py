import asyncio
import inspect
import json
import logging
import os
import re
import time
import unicodedata
import webbrowser
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Lock
from urllib.parse import parse_qs, urlparse

from anthropic import AsyncAnthropic
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from google import genai
from google.genai import types
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider, TokenStorage
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken
from pydantic import AnyUrl, BaseModel, Field

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("dropi_shield")
logger.setLevel(logging.INFO)

# Compatibilidad automática entre MCP SDK v2 (httpx2 + AuthorizationCodeResult) y v1 (httpx)
try:
    import httpx2 as mcp_httpx
except ImportError:
    import httpx as mcp_httpx

try:
    from mcp.client.auth import AuthorizationCodeResult
except ImportError:
    AuthorizationCodeResult = None

# URL oficial del conector remoto MCP de Dropi
DROPI_MCP_URL = os.getenv("DROPI_MCP_URL", "https://mcp.dropi.co/mcp")
REDIRECT_URI = "http://localhost:8765/callback"
TOKEN_FILE = "dropi_tokens.json"
DRY_RUN = True  # Regla #3: Impide crear/modificar pedidos reales sin aprobación humana

NEW_BUYER_MAX_ORDERS = int(os.getenv("NEW_BUYER_MAX_ORDERS", "2"))  # <= N pedidos = comprador nuevo / poco historial

app = FastAPI(title="Dropi Anti-Return Shield API", version="2.2.0")


# --- 1. UTILIDADES DE PRIVACIDAD (REGLA #2 HACKATÓN) ---
def mask_sensitive_data(text: str) -> str:
    if not text:
        return ""
    # Conserva el prefijo y los dos últimos dígitos de números móviles ecuatorianos.
    pattern = r"(?<!\d)(\+?593\s?9\d|09\d)((?:[\s-]?\d){7})(?!\d)"

    def replace_phone(match: re.Match) -> str:
        last_two_digits = re.sub(r"\D", "", match.group(2))[-2:]
        return f"{match.group(1)}*****{last_two_digits}"

    return re.sub(pattern, replace_phone, text)


def mask_name(name: str) -> str:
    parts = name.strip().split()
    return " ".join(f"{part[0].upper()}***" for part in parts)


def mask_name_in_text(text: str, name: str) -> str:
    for part in name.strip().split():
        if len(part) > 1:
            text = re.sub(
                rf"(?<!\w){re.escape(part)}(?!\w)",
                f"{part[0].upper()}***",
                text,
                flags=re.IGNORECASE,
            )
    return text


def extract_json_dict(raw_text: str) -> dict:
    """Extrae JSON limpio incluso si el LLM envuelve la respuesta en bloques markdown."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


# --- 2. GESTIÓN DE API KEYS MULTI-PROVEEDOR (GEMINI + ANTHROPIC) ---
class AIProviderConfig(BaseModel):
    provider: str = Field(..., description="'gemini' o 'anthropic'")
    api_key: str = Field(..., description="API key del proveedor de IA")
    model: str = Field(default="", description="Modelo opcional")


_user_configs: dict[str, AIProviderConfig] = {}
_configs_lock = Lock()


def set_ai_config(provider: str, api_key: str, model: str = "") -> None:
    with _configs_lock:
        _user_configs[provider] = AIProviderConfig(
            provider=provider, api_key=api_key.strip(), model=model.strip()
        )


def get_ai_config(provider: str) -> AIProviderConfig | None:
    with _configs_lock:
        return _user_configs.get(provider)


def list_configured_providers() -> list[str]:
    with _configs_lock:
        return [k for k, v in _user_configs.items() if v.api_key]


def resolve_api_key(provider: str, request_key: str | None = None) -> str | None:
    if request_key and request_key.strip():
        return request_key.strip()
    cfg = get_ai_config(provider)
    if cfg and cfg.api_key:
        return cfg.api_key
    if provider == "gemini":
        return os.getenv("GEMINI_API_KEY")
    if provider == "anthropic":
        return os.getenv("ANTHROPIC_API_KEY")
    return None


def resolve_model(provider: str, request_model: str | None = None) -> str:
    if request_model and request_model.strip():
        return request_model.strip()
    cfg = get_ai_config(provider)
    if cfg and cfg.model:
        return cfg.model
    if provider == "gemini":
        return "gemini-2.5-flash"
    if provider == "anthropic":
        return "claude-sonnet-5-5"
    return ""


# --- 3. ALMACENAMIENTO Y CONEXIÓN OAUTH MCP (COMPATIBLE SDK v2 y v1) ---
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
        server.timeout = 300  # Hasta 5 minutos para iniciar sesión y 2FA en Dropi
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

    # MCP SDK v2 espera AuthorizationCodeResult; v1 espera una tupla (code, state)
    if AuthorizationCodeResult is not None:
        return AuthorizationCodeResult(
            code=result["code"],
            state=result["state"],
            iss=result["iss"],
        )
    return result["code"], result["state"]


def get_oauth_provider() -> OAuthClientProvider:
    return OAuthClientProvider(
        server_url=DROPI_MCP_URL,
        client_metadata=OAuthClientMetadata(
            client_name="Dropi Enterprise Shield",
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
        # MCP SDK v2.x: auth y timeouts van en httpx2.AsyncClient
        timeout = mcp_httpx.Timeout(300.0, read=300.0)
        async with mcp_httpx.AsyncClient(auth=oauth_auth, timeout=timeout) as http_client:
            async with streamable_http_client(DROPI_MCP_URL, http_client=http_client) as streams:
                read_stream, write_stream = streams
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session
    else:
        # MCP SDK v1.x fallback
        async with streamable_http_client(DROPI_MCP_URL, auth=oauth_auth) as streams:
            read_stream, write_stream = streams
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session


# --- 4. MODELOS PYDANTIC ---
DEFAULT_CITIES = [  # Pesos = SUPUESTO editable de mezcla de ventas (no son datos de Dropi)
    {"city": "Guayaquil", "weight": 30},
    {"city": "Quito", "weight": 28},
    {"city": "Cuenca", "weight": 9},
    {"city": "Machala", "weight": 7},
    {"city": "Ambato", "weight": 6},
    {"city": "Portoviejo", "weight": 6},
    {"city": "Santa Elena", "weight": 4},
    {"city": "Loja", "weight": 4},
]


class OrderEvaluationRequest(BaseModel):
    source: str = "REAL_MCP"  # "REAL_MCP" o "SIMULATED"
    customer_name: str
    phone: str
    city: str
    product: str
    amount: float
    provider: str = "gemini"  # "gemini" o "anthropic"
    api_key: str | None = None
    model: str | None = None


class IdentityCheckRequest(BaseModel):
    cedula: str
    address: str = ""
    city: str = ""
    consent: bool = False  # LOPDP: el comprador aceptó el tratamiento de sus datos
    base_score: float = 0  # risk_score devuelto por /api/evaluate


class CityWeight(BaseModel):
    city: str
    weight: float = 1.0


class ProfitRequest(BaseModel):
    source: str = "REAL_MCP"  # "REAL_MCP" o "SIMULATED"
    query: str
    sale_price: float | None = None
    cities: list[CityWeight] = Field(default_factory=lambda: [CityWeight(**c) for c in DEFAULT_CITIES])
    return_rate: float = 0.20  # fracción 0-1
    return_freight_factor: float = 1.0  # costo del flete de regreso como múltiplo del flete de ida
    platform_fee: float = 0.0  # comisión fija USD por pedido entregado
    cpa_target: float = 0.0  # costo publicitario por pedido generado (USD)
    target_profit: float = 0.0  # utilidad esperada mínima por pedido (USD)
    provider: str = "gemini"
    api_key: str | None = None
    model: str | None = None


# --- 5. VERIFICACIÓN DE IDENTIDAD PARA COMPRADORES NUEVOS ---
def mask_cedula(cedula: str) -> str:
    digits = re.sub(r"\D", "", cedula or "")
    return f"{digits[:2]}******{digits[-2:]}" if len(digits) == 10 else "***"


def validate_cedula(cedula: str) -> tuple[bool, str]:
    """Algoritmo oficial Módulo 10. Solo prueba que el número está bien formado, NO que exista ni sea del comprador."""
    digits = re.sub(r"\D", "", cedula or "")
    if len(digits) != 10:
        return False, "Debe tener exactamente 10 dígitos."
    province = int(digits[:2])
    if not (1 <= province <= 24 or province == 30):
        return False, "Código de provincia inválido."
    if int(digits[2]) >= 6:
        return False, "Tercer dígito inválido para persona natural."
    total = 0
    for i, coef in enumerate([2, 1, 2, 1, 2, 1, 2, 1, 2]):
        prod = int(digits[i]) * coef
        total += prod - 9 if prod >= 10 else prod
    check = (10 - total % 10) % 10
    if check != int(digits[9]):
        return False, "El dígito verificador no coincide (Módulo 10)."
    return True, "Formato válido (Módulo 10)."


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower().strip()


_nominatim_lock = asyncio.Lock()
_last_nominatim_call = 0.0


async def geocode_address(address: str, city: str) -> dict:
    """OpenStreetMap Nominatim (gratis, sin API key). Política: máx. 1 req/seg y User-Agent propio."""
    global _last_nominatim_call
    query = ", ".join(p for p in (address.strip(), city.strip(), "Ecuador") if p)
    contact = os.getenv("NOMINATIM_CONTACT", "hackathon-demo")
    async with _nominatim_lock:
        wait = 1.1 - (time.monotonic() - _last_nominatim_call)
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            async with mcp_httpx.AsyncClient(
                timeout=10.0, headers={"User-Agent": f"DropiAntiReturnShield/2.2 ({contact})"}
            ) as client:
                r = await client.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": query, "format": "json", "addressdetails": 1, "limit": 1, "countrycodes": "ec"},
                )
                r.raise_for_status()
                data = r.json()
        except Exception as e:  # sin red, bloqueo, timeout: no penalizamos al comprador
            logger.warning("Nominatim no disponible: %s", e)
            return {"status": "NO_DISPONIBLE", "detail": "No se pudo consultar OpenStreetMap; sin efecto en el score."}
        finally:
            _last_nominatim_call = time.monotonic()

    if not data:
        return {"status": "NO_ENCONTRADA", "detail": "La dirección no aparece en OpenStreetMap (cobertura parcial en Ecuador: señal débil)."}
    addr = data[0].get("address", {})
    places = [addr.get(k, "") for k in ("city", "town", "village", "municipality", "county", "state_district", "suburb")]
    target = _norm(city)
    if target and any(target in _norm(p) or (_norm(p) and _norm(p) in target) for p in places):
        return {"status": "COINCIDE", "detail": f"Dirección ubicada en {city}."}
    found = next((p for p in places if p), "otra zona")
    return {"status": "CIUDAD_NO_COINCIDE", "detail": f"La dirección ubica en '{found}', no en '{city}'."}


def combine_identity_risk(base_score: float, cedula_ok: bool, geo_status: str) -> tuple[float, str, list[str]]:
    score, notes = float(base_score), []
    if not cedula_ok:
        score += 40
        notes.append("Cédula con formato inválido: +40 al riesgo.")
    if geo_status == "CIUDAD_NO_COINCIDE":
        score += 20
        notes.append("Dirección no coincide con la ciudad declarada: +20.")
    elif geo_status == "NO_ENCONTRADA":
        score += 10
        notes.append("Dirección no encontrada en OSM: +10 (señal débil).")
    score = max(0.0, min(100.0, score))
    decision = "RETENER" if (score >= 60 or not cedula_ok) else "APROBAR"
    return score, decision, notes


# --- 6. CALCULADORA DE RENTABILIDAD REAL (matemática determinista, sin LLM) ---
def unit_economics(price: float, cost: float, ship: float, r: float, k: float, fee: float, cpa: float, target: float) -> dict:
    """Utilidad esperada por pedido DESPACHADO.
    Entregado (prob 1-r): precio - costo proveedor - flete - comisión.
    Devuelto  (prob r)  : se pierde el flete de ida + flete de regreso (k * flete); el producto vuelve al proveedor.
    """
    r = max(0.0, min(0.95, r))
    delivered_profit = price - cost - ship - fee
    return_loss = ship * (1 + k)
    before_ads = (1 - r) * delivered_profit - r * return_loss
    after_ads = before_ads - cpa
    denom = delivered_profit + return_loss
    breakeven_r = delivered_profit / denom if delivered_profit > 0 and denom > 0 else 0.0
    min_price = cost + ship + fee + (target + cpa + r * return_loss) / (1 - r)
    return {
        "delivered_profit": delivered_profit,
        "expected_before_ads": before_ads,
        "expected_after_ads": after_ads,
        "cpa_max_per_order": before_ads,
        "cpa_max_per_delivered": before_ads / (1 - r),
        "breakeven_return_rate": breakeven_r,
        "min_price": min_price,
    }


def compute_profitability(product: dict, quotes: list[dict], req: ProfitRequest, price: float) -> dict:
    cost = float(product["supplier_price"])
    weights = {_norm(c.city): max(0.0, c.weight) for c in req.cities}
    rows, skipped = [], []
    for q in quotes:
        ship = q.get("shipping_cost")
        if not isinstance(ship, (int, float)):
            skipped.append({"city": q.get("city", "?"), "reason": q.get("note") or "Sin cotización / sin cobertura"})
            continue
        w = weights.get(_norm(q.get("city", "")), 1.0)
        eco = unit_economics(price, cost, float(ship), req.return_rate, req.return_freight_factor,
                             req.platform_fee, req.cpa_target, req.target_profit)
        after = eco["expected_after_ads"]
        status = "PIERDE" if after <= 0 else ("AJUSTADO" if after < max(req.target_profit, 0.10 * price) else "RENTABLE")
        rows.append({"city": q.get("city"), "carrier": q.get("carrier"), "weight": w, "shipping": float(ship),
                     "status": status, **eco})
    total_w = sum(r["weight"] for r in rows) or 1.0
    for r in rows:
        r["weight_pct"] = round(100 * r["weight"] / total_w, 1)
    avg_ship = sum(r["shipping"] * r["weight"] for r in rows) / total_w if rows else 0.0
    summary = unit_economics(price, cost, avg_ship, req.return_rate, req.return_freight_factor,
                             req.platform_fee, req.cpa_target, req.target_profit) if rows else {}
    losing = [r["city"] for r in rows if r["status"] == "PIERDE"]
    if not rows:
        verdict = "SIN_DATOS"
    elif summary["expected_after_ads"] <= 0:
        verdict = "NO_RENTABLE"
    elif summary["expected_after_ads"] < max(req.target_profit, 0.10 * price):
        verdict = "AJUSTADO"
    else:
        verdict = "VIABLE"
    advice = []
    if rows:
        advice.append(f"Para no perder dinero con {req.return_rate:.0%} de devoluciones y CPA ${req.cpa_target:.2f}, "
                      f"vende a ${summary['min_price']:.2f} o más (precio mínimo para la utilidad objetivo).")
        if losing:
            advice.append("Pierdes dinero en: " + ", ".join(losing) + ". Considera excluir esas ciudades de tus anuncios.")
        advice.append(f"Tu tolerancia máxima de devoluciones (promedio ponderado) es {summary['breakeven_return_rate']:.0%}.")
    return {
        "product": {"name": product.get("name"), "id": product.get("id"), "supplier_price": cost, "sale_price": price},
        "cities": rows, "skipped": skipped, "summary": summary, "avg_shipping": avg_ship, "verdict": verdict,
        "advice": advice,
        "assumptions": {
            "return_rate": req.return_rate, "return_freight_factor": req.return_freight_factor,
            "platform_fee": req.platform_fee, "cpa_target": req.cpa_target, "target_profit": req.target_profit,
            "note": "Tasa de devolución, flete de regreso, comisión y pesos por ciudad son SUPUESTOS tuyos; "
                    "el precio proveedor y los fletes vienen del MCP de Dropi (modo REAL_MCP).",
        },
    }


SIMULATED_SHIPPING = {  # DATOS DE EJEMPLO declarados como simulados (no son tarifas reales)
    "quito": 6.2, "guayaquil": 5.4, "cuenca": 6.8, "santa elena": 6.0,
    "machala": 6.4, "ambato": 6.5, "portoviejo": 6.3, "loja": 7.4,
}


def simulated_market_data(req: ProfitRequest) -> dict:
    return {
        "product": {"id": "SIM-001", "name": req.query, "supplier_price": 18.50, "suggested_price": 39.99},
        "quotes": [{"city": c.city, "shipping_cost": SIMULATED_SHIPPING.get(_norm(c.city), 7.0),
                    "carrier": "EJEMPLO", "note": "dato simulado"} for c in req.cities],
    }


# --- 7. AGENTE LLM + MCP (Gemini o Claude) ---
MAX_AGENT_STEPS = 25

SHIELD_INSTRUCTION = (
    "Eres 'Dropi Anti-Return Shield', un motor experto de prevención de devoluciones para "
    "e-commerce contra entrega (COD) en Ecuador. "
    "Usa las herramientas MCP de Dropi disponibles para: "
    "1) Consultar el historial o huella digital de entregas del teléfono del comprador (get_customer_fingerprint_profile). "
    "2) Verificar cobertura logística y cotizar el costo exacto del flete hacia la ciudad destino en Ecuador. "
    "3) Si aplica, revisar órdenes existentes relacionadas. "
    "Criterio: Si la efectividad de entregas es baja (ej. <60%), no hay historial confiable en zona de alto flete "
    "o hay señales de pedido fantasma, marca 'RETENER' (riesgo alto >= 60). Si es buen comprador, marca 'APROBAR'. "
    "NO inventes datos: si una herramienta no devuelve historial, di 'Sin historial' y total_orders 0. "
    "Devuelve SIEMPRE y ÚNICAMENTE un objeto JSON válido con esta estructura exacta (sin bloques markdown): "
    '{"decision": "APROBAR" o "RETENER", '
    '"risk_score": numero_0_a_100, '
    '"delivery_rate": "porcentaje o Sin historial", '
    '"total_orders": numero_entero_de_pedidos_previos_del_comprador_o_null, '
    '"shipping_cost_est": "$valor USD", '
    '"reason": "explicacion clara y breve del analisis sin exponer datos completos", '
    '"whatsapp_message": "mensaje amable y persuasivo listo para enviar al comprador para confirmar direccion y disponibilidad de pago contra entrega"}'
)

PROFIT_INSTRUCTION = (
    "Eres un analista de rentabilidad para dropshipping COD en Ecuador con acceso al MCP de Dropi. "
    "Tareas: 1) Busca el producto pedido con list_products y elige la mejor coincidencia. "
    "2) Para CADA ciudad destino indicada, resuelve su ubicación con search_cities (o list_departments) y llama a "
    "quote_shipping con ese producto, cantidad 1 y pago contra entrega si la herramienta lo pide. "
    "3) NO inventes cifras: si no hay cotización o cobertura, pon shipping_cost en null y explica en 'note'. "
    "Devuelve ÚNICAMENTE un JSON válido, sin markdown: "
    '{"product": {"id": "...", "name": "...", "supplier_price": numero_usd, "suggested_price": numero_usd_o_null}, '
    '"quotes": [{"city": "...", "shipping_cost": numero_usd_o_null, "carrier": "...", "note": "..."}]}'
)


def tool_schema(t) -> dict:
    return getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {"type": "object", "properties": {}}


async def execute_mcp_tool_safely(session: ClientSession, tool_name: str, args: dict, mcp_logs: list[str]) -> dict:
    """Ejecuta herramientas de lectura en MCP y bloquea escrituras si DRY_RUN está activo."""
    write_keywords = ["create", "crear", "update", "actualizar", "delete", "eliminar", "cancel", "dispatch"]
    if DRY_RUN and any(w in tool_name.lower() for w in write_keywords):
        logger.info("Herramienta MCP bloqueada por DRY_RUN: %s", tool_name)
        mcp_logs.append(f"[DRY_RUN] Escritura bloqueada por Regla #3: {tool_name}")
        return {"status": "blocked_by_dry_run", "requires_human_approval": True}

    logger.info("Iniciando herramienta MCP: %s", tool_name)
    mcp_logs.append(f"[MCP LIVE] {tool_name} (argumentos omitidos)")
    try:
        res = await session.call_tool(tool_name, arguments=args)
    except Exception as e:  # el agente puede continuar con las demás ciudades
        logger.warning("Falló %s: %s", tool_name, e)
        mcp_logs.append(f"[MCP ERROR] {tool_name}: {str(e)[:120]}")
        return {"error": str(e)[:300]}
    raw_text = "\n".join([c.text for c in res.content if hasattr(c, "text")])
    logger.info("Herramienta MCP finalizada: %s", tool_name)
    return {"result": raw_text[:12000]}


async def run_with_gemini(api_key, model_name, system, prompt, session, mcp_tools, mcp_logs) -> dict:
    gemini = genai.Client(api_key=api_key)
    gemini_tools = (
        [types.Tool(function_declarations=[
            types.FunctionDeclaration(name=t.name, description=t.description or "", parameters_json_schema=tool_schema(t))
            for t in mcp_tools])]
        if mcp_tools else []
    )
    # Gemini no admite response_mime_type=json junto con function calling; el JSON se extrae del texto.
    chat = gemini.aio.chats.create(
        model=model_name,
        config=types.GenerateContentConfig(system_instruction=system, tools=gemini_tools, temperature=0.1),
    )
    logger.info("Enviando solicitud a Gemini (modelo: %s)", model_name)
    response = await chat.send_message(prompt)
    steps = 0
    while response.function_calls:
        steps += 1
        if steps > MAX_AGENT_STEPS:
            raise RuntimeError("El agente excedió el máximo de pasos con herramientas MCP.")
        calls = list(response.function_calls)
        outs = await asyncio.gather(
            *[execute_mcp_tool_safely(session, c.name, dict(c.args) if c.args else {}, mcp_logs) for c in calls]
        )
        parts = [types.Part.from_function_response(name=c.name, response=o) for c, o in zip(calls, outs)]
        response = await chat.send_message(parts)
    return extract_json_dict(response.text)


async def run_with_anthropic(api_key, model_name, system, prompt, session, mcp_tools, mcp_logs) -> dict:
    client = AsyncAnthropic(api_key=api_key)
    anthropic_tools = [
        {"name": t.name, "description": t.description or f"Herramienta MCP {t.name}", "input_schema": tool_schema(t)}
        for t in mcp_tools
    ]
    messages = [{"role": "user", "content": prompt}]
    for _ in range(MAX_AGENT_STEPS):
        kwargs = {"model": model_name, "max_tokens": 3000, "system": system, "messages": messages}
        if anthropic_tools:
            kwargs["tools"] = anthropic_tools
        response = await client.messages.create(**kwargs)
        if response.stop_reason != "tool_use":
            return extract_json_dict("\n".join(b.text for b in response.content if hasattr(b, "text")))
        messages.append({"role": "assistant", "content": response.content})
        blocks = [b for b in response.content if b.type == "tool_use"]
        outs = await asyncio.gather(
            *[execute_mcp_tool_safely(session, b.name, dict(b.input) if isinstance(b.input, dict) else {}, mcp_logs)
              for b in blocks]
        )
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(o, ensure_ascii=False)}
            for b, o in zip(blocks, outs)
        ]})
    raise RuntimeError("El agente excedió el máximo de pasos con herramientas MCP.")


async def run_agent_with_mcp(provider: str, api_key: str, model_name: str, system: str, prompt: str, mcp_logs: list[str]) -> dict:
    async with open_dropi_mcp_session() as session:
        mcp_tools = (await session.list_tools()).tools
        mcp_logs.append(f"[MCP INIT] Conectado a {DROPI_MCP_URL} ({len(mcp_tools)} tools)")
        runner = run_with_gemini if provider == "gemini" else run_with_anthropic
        return await runner(api_key, model_name, system, prompt, session, mcp_tools, mcp_logs)


def require_ai(provider_raw: str, key: str | None, model: str | None) -> tuple[str, str, str]:
    provider = provider_raw.lower().strip()
    if provider not in ("gemini", "anthropic"):
        raise HTTPException(status_code=400, detail="Proveedor inválido. Selecciona 'gemini' o 'anthropic'.")
    api_key = resolve_api_key(provider, key)
    if not api_key:
        raise HTTPException(status_code=400, detail=f"Falta configurar la API Key para {provider.upper()}. Ingrésala en el panel superior de la pantalla.")
    return provider, api_key, resolve_model(provider, model)


# --- 8. ENDPOINTS FASTAPI ---
@app.get("/", response_class=HTMLResponse)
async def serve_dashboard():
    if not os.path.exists("index.html"):
        return HTMLResponse("<h1>Error: No se encontró index.html en la carpeta actual</h1>", status_code=404)
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.post("/api/config")
async def save_ai_config(config: AIProviderConfig):
    provider = config.provider.lower().strip()
    if provider not in ("gemini", "anthropic"):
        raise HTTPException(status_code=400, detail="Proveedor no válido. Usa 'gemini' o 'anthropic'.")
    if not config.api_key.strip():
        raise HTTPException(status_code=400, detail="La API Key no puede estar vacía.")
    set_ai_config(provider, config.api_key, config.model)
    return {"status": "ok", "provider": provider, "configured": True}


@app.get("/api/config")
async def list_ai_configs():
    return {
        "configured_providers": list_configured_providers(),
        "env_gemini": bool(os.getenv("GEMINI_API_KEY")),
        "env_anthropic": bool(os.getenv("ANTHROPIC_API_KEY")),
        "dry_run": DRY_RUN,
        "mcp_url": DROPI_MCP_URL,
    }


@app.get("/api/tools")
async def list_dropi_tools():
    """Verifica conexión con Dropi MCP y lista las herramientas disponibles."""
    try:
        async with open_dropi_mcp_session() as session:
            tools = (await session.list_tools()).tools
            return {"connected": True, "tools": [t.name for t in tools]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"No se pudo conectar a Dropi MCP: {e}")


@app.post("/api/evaluate")
async def evaluate_order(order: OrderEvaluationRequest):
    """Orquesta Gemini o Claude + MCP de Dropi para evaluar riesgo de devolución."""
    provider, api_key, model_name = require_ai(order.provider, order.api_key, order.model)
    mcp_logs: list[str] = []
    prompt = (
        f"Evalúa esta orden entrante (Origen: {order.source}):\n"
        f"- Cliente: {order.customer_name}\n"
        f"- Teléfono: {order.phone}\n"
        f"- Ciudad destino (Ecuador): {order.city}\n"
        f"- Producto: {order.product}\n"
        f"- Valor contra entrega (COD): ${order.amount:.2f} USD"
    )
    try:
        logger.info("Inicia evaluación: proveedor=%s modelo=%s", provider, model_name)
        verdict = await run_agent_with_mcp(provider, api_key, model_name, SHIELD_INSTRUCTION, prompt, mcp_logs)
    except Exception as e:
        logger.exception("Falló la evaluación: proveedor=%s modelo=%s", provider, model_name)
        raise HTTPException(status_code=500, detail=f"Error durante evaluación ({provider}): {str(e)}")

    try:
        verdict["risk_score"] = float(verdict.get("risk_score", 0))
    except (TypeError, ValueError):
        verdict["risk_score"] = 0.0
    try:
        total_orders = int(verdict.get("total_orders"))
    except (TypeError, ValueError):
        total_orders = None
    # Diferenciador: comprador nuevo o con poco historial => cédula + dirección obligatorias
    is_new = total_orders is None or total_orders <= NEW_BUYER_MAX_ORDERS
    verdict["total_orders"] = total_orders
    verdict["identity_required"] = is_new
    verdict["new_buyer_threshold"] = NEW_BUYER_MAX_ORDERS

    # Regla #2 Hackatón: Anonimización obligatoria antes de enviar a pantalla
    verdict["masked_customer"] = mask_name(order.customer_name)
    verdict["masked_phone"] = mask_sensitive_data(order.phone)
    verdict["reason"] = mask_sensitive_data(mask_name_in_text(str(verdict.get("reason", "")), order.customer_name))
    verdict["whatsapp_message"] = mask_sensitive_data(
        mask_name_in_text(str(verdict.get("whatsapp_message", "")), order.customer_name)
    )
    verdict["mcp_trace"] = mcp_logs
    verdict["source"] = order.source
    verdict["provider_used"] = f"{provider.upper()} ({model_name})"
    verdict["dry_run"] = DRY_RUN
    return verdict


@app.post("/api/identity/check")
async def identity_check(req: IdentityCheckRequest):
    """Verificación de identidad local + fuentes abiertas. La cédula NO se envía al LLM ni a terceros."""
    if not req.consent:
        raise HTTPException(status_code=400, detail="Se requiere el consentimiento del comprador para tratar su cédula (LOPDP).")
    cedula_ok, cedula_msg = validate_cedula(req.cedula)
    if req.address.strip():
        geo = await geocode_address(req.address, req.city)
    else:
        geo = {"status": "OMITIDA", "detail": "No se ingresó dirección."}
    score, decision, notes = combine_identity_risk(req.base_score, cedula_ok, geo["status"])
    checks = [
        {"name": "Cédula – Módulo 10", "source": "REAL (cálculo local)", "ok": cedula_ok, "detail": cedula_msg,
         "caveat": "Formato válido no prueba que la cédula sea del comprador."},
        {"name": "Dirección – OpenStreetMap", "source": "REAL (Nominatim)", "ok": geo["status"] == "COINCIDE",
         "status": geo["status"], "detail": geo["detail"]},
        {"name": "Nombre vs. cédula (Registro Civil)", "source": "NO INTEGRADO", "ok": None,
         "detail": "Requiere un proveedor de verificación de identidad de pago; fuera del alcance de la demo."},
        {"name": "Deudas SRI / procesos SATJE", "source": "NO INTEGRADO", "ok": None,
         "detail": "Protegidos por captcha y son datos sensibles; no se simulan para no emitir juicios falsos sobre personas."},
    ]
    return {
        "masked_cedula": mask_cedula(req.cedula),
        "checks": checks,
        "base_score": req.base_score,
        "adjusted_score": score,
        "final_decision": decision,
        "notes": notes,
    }


@app.post("/api/profit")
async def profit_analysis(req: ProfitRequest):
    """Cazador de productos: cruza list_products + quote_shipping y calcula rentabilidad real."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Indica el producto a analizar.")
    if not req.cities:
        raise HTTPException(status_code=400, detail="Agrega al menos una ciudad.")
    mcp_logs: list[str] = []
    provider_used = "N/A (datos de ejemplo)"

    if req.source == "SIMULATED":
        data = simulated_market_data(req)
        mcp_logs.append("[SIMULADO] Precios y fletes de ejemplo; NO provienen de Dropi.")
    else:
        provider, api_key, model_name = require_ai(req.provider, req.api_key, req.model)
        provider_used = f"{provider.upper()} ({model_name})"
        prompt = (
            f"Producto a buscar: {req.query}\n"
            f"Ciudades destino (Ecuador): {', '.join(c.city for c in req.cities)}\n"
            "Obtén el precio proveedor y cotiza el flete a cada ciudad."
        )
        try:
            data = await run_agent_with_mcp(provider, api_key, model_name, PROFIT_INSTRUCTION, prompt, mcp_logs)
        except Exception as e:
            logger.exception("Falló el análisis de rentabilidad")
            raise HTTPException(status_code=500, detail=f"Error durante el análisis ({provider}): {str(e)}")

    product = data.get("product") or {}
    try:
        product["supplier_price"] = float(product["supplier_price"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Dropi no devolvió el precio proveedor del producto. Prueba con otro nombre o ID.")
    price = req.sale_price if req.sale_price else product.get("suggested_price")
    try:
        price = float(price)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Dropi no devolvió un precio sugerido; ingresa tu precio de venta.")

    result = compute_profitability(product, data.get("quotes") or [], req, price)
    result.update({"source": req.source, "mcp_trace": mcp_logs, "provider_used": provider_used, "dry_run": DRY_RUN})
    return result
