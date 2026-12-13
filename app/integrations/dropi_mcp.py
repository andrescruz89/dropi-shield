"""Implementación real de DropiGateway sobre el servidor MCP de Dropi."""

import asyncio
import time
from typing import Any
from uuid import uuid4

from app.config import MCP_CACHE_TTL_SECONDS, MCP_TIMEOUT_SECONDS
from app.domain.models import DataSource
from app.infra.logging import logger
from app.integrations.dropi_gateway import DropiGateway
from app.integrations.dropi_oauth import open_dropi_mcp_session
from app.integrations.toon_parser import (
    parse_toon_key_values,
    parse_toon_products,
    parse_toon_quotes,
    parse_toon_tabular,
)

# Tabla local de respaldo para ciudades frecuentes de Ecuador (verificado con search_cities)
ECUADOR_CITY_FALLBACK = {
    "GUAYAQUIL": {"id": 732, "department_id": 44, "name": "GUAYAQUIL", "cod_dane": "201001002001", "zip_code": "1", "state": "GUAYAS"},
    "QUITO": {"id": 657, "department_id": 43, "name": "QUITO", "cod_dane": "101001001001", "zip_code": "1", "state": "PICHINCHA"},
    "CUENCA": {"id": 545, "department_id": 53, "name": "CUENCA", "cod_dane": "010150", "zip_code": "1", "state": "AZUAY"},
}


class McpDropiGateway(DropiGateway):
    """Cliente real contra https://mcp.dropi.co/mcp con caché corta de solo lectura."""

    source: DataSource = "REAL_MCP"

    def __init__(self):
        self._cache: dict[str, tuple[float, Any]] = {}

    def _get_cached(self, key: str) -> Any | None:
        entry = self._cache.get(key)
        if not entry:
            return None
        ts, val = entry
        if time.monotonic() - ts > MCP_CACHE_TTL_SECONDS:
            self._cache.pop(key, None)
            return None
        return val

    def _set_cached(self, key: str, val: Any) -> None:
        self._cache[key] = (time.monotonic(), val)

    async def _call_tool_text(self, tool_name: str, args: dict[str, Any], trace: list[str]) -> str:
        logger.info("MCP call: %s", tool_name)
        trace.append(f"[MCP LIVE] {tool_name}")
        async with open_dropi_mcp_session() as session:
            res = await asyncio.wait_for(
                session.call_tool(tool_name, arguments=args),
                timeout=MCP_TIMEOUT_SECONDS,
            )
            return "\n".join(c.text for c in res.content if hasattr(c, "text"))

    async def list_tools(self) -> list[str]:
        async with open_dropi_mcp_session() as session:
            tools = (await asyncio.wait_for(session.list_tools(), timeout=MCP_TIMEOUT_SECONDS)).tools
            return [t.name for t in tools]

    async def list_products(
        self,
        search: str = "",
        category: str | None = None,
        page_size: int = 30,
        start_data: int = 0,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        cache_key = f"products:{search}:{category}:{page_size}:{start_data}"
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached, [f"[MCP CACHE] list_products"]

        args: dict[str, Any] = {"search": search, "page_size": page_size, "start_data": start_data, "get_stock": True}
        if category:
            args["category"] = category
        trace: list[str] = []
        raw = await self._call_tool_text("list_products", args, trace)
        parsed = parse_toon_products(raw)
        normalized = [self._normalize_product(p) for p in parsed]
        self._set_cached(cache_key, normalized)
        return normalized, trace

    @staticmethod
    def _normalize_product(p: dict[str, Any]) -> dict[str, Any]:
        variations = p.get("variations") or []
        stock = p.get("stock") or 0
        if (not stock) and variations:
            stock = sum(int(v.get("stock") or 0) for v in variations)
        gallery = p.get("gallery") or []
        image_url = str(gallery[0]) if gallery else ""
        categories = p.get("categories") or []
        return {
            "id": int(p["id"]),
            "name": str(p.get("name") or ""),
            "supplier_price": float(p.get("sale_price") or p.get("simple_price") or 0.0),
            "suggested_price": float(p["suggested_price"]) if p.get("suggested_price") is not None else None,
            "stock": int(stock),
            "categories": categories,
            "category": categories[0] if categories else "",
            "image_url": image_url,
            "variations": variations,
            "type": "VARIABLE" if variations else "SIMPLE",
        }

    async def get_product_by_id(self, dropi_product_id: int, search_hint: str = "") -> tuple[dict[str, Any] | None, list[str]]:
        trace: list[str] = []
        # Primero busca con hint o sin filtro en página 0
        items, t1 = await self.list_products(search=search_hint, page_size=50, start_data=0)
        trace.extend(t1)
        for item in items:
            if int(item["id"]) == int(dropi_product_id):
                return item, trace
        if search_hint:
            items2, t2 = await self.list_products(search="", page_size=50, start_data=0)
            trace.extend(t2)
            for item in items2:
                if int(item["id"]) == int(dropi_product_id):
                    return item, trace
        return None, trace

    async def list_carriers(self) -> tuple[list[dict[str, Any]], list[str]]:
        cached = self._get_cached("carriers")
        if cached is not None:
            return cached, ["[MCP CACHE] list_carriers"]
        trace: list[str] = []
        raw = await self._call_tool_text("list_carriers", {}, trace)
        carriers = parse_toon_tabular(raw, "items")
        self._set_cached("carriers", carriers)
        return carriers, trace

    async def resolve_city(self, city_name: str) -> tuple[dict[str, Any] | None, list[str]]:
        clean = city_name.strip()
        cache_key = f"city:{clean.upper()}"
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached, ["[MCP CACHE] search_cities"]

        trace: list[str] = []
        try:
            raw = await self._call_tool_text("search_cities", {"name": clean}, trace)
            rows = parse_toon_tabular(raw, "items")
            if rows:
                city = rows[0]
                self._set_cached(cache_key, city)
                return city, trace
        except Exception as exc:
            logger.warning("search_cities falló para %s: %s", clean, exc)

        fallback = ECUADOR_CITY_FALLBACK.get(clean.upper())
        return fallback, trace

    async def quote_shipping(
        self,
        city_name: str,
        dropi_product_id: int,
        quantity: int,
        unit_price: float,
        variation_id: int | None = None,
        cash_on_delivery: bool = True,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        trace: list[str] = []
        city, t_city = await self.resolve_city(city_name)
        trace.extend(t_city)
        if not city:
            raise ValueError(f"No se pudo resolver la ciudad '{city_name}' en Dropi.")

        carriers, t_car = await self.list_carriers()
        trace.extend(t_car)
        carrier_id_by_name = {str(c.get("name", "")).upper(): c.get("id") for c in carriers}

        dest = {
            "id": int(city["id"]),
            "zip_code": str(city.get("zip_code") or "1"),
        }
        if city.get("cod_dane"):
            dest["dane_code"] = str(city["cod_dane"])

        prod_item: dict[str, Any] = {
            "id": int(dropi_product_id),
            "type": "VARIABLE" if variation_id else "SIMPLE",
            "quantity": int(quantity),
            "price": float(unit_price),
        }
        if variation_id:
            prod_item["variation_id"] = int(variation_id)

        args = {
            "cash_on_delivery": cash_on_delivery,
            "destination_city": dest,
            "products": [prod_item],
        }
        raw = await self._call_tool_text("quote_shipping", args, trace)
        quotes = parse_toon_quotes(raw)
        for q in quotes:
            cname = str(q.get("carrier") or q.get("carrier_name") or "").upper()
            q["carrier_id"] = carrier_id_by_name.get(cname)
        return quotes, trace

    async def list_orders(self, result_number: int = 50) -> tuple[list[dict[str, Any]], list[str]]:
        cached = self._get_cached(f"orders:{result_number}")
        if cached is not None:
            return cached, ["[MCP CACHE] list_orders"]
        trace: list[str] = []
        raw = await self._call_tool_text("list_orders", {"result_number": result_number}, trace)
        orders = parse_toon_tabular(raw, "items")
        self._set_cached(f"orders:{result_number}", orders)
        return orders, trace

    async def get_customer_fingerprint(self, phone: str) -> tuple[dict[str, Any], list[str]]:
        trace: list[str] = []
        clean_phone = "".join(ch for ch in phone if ch.isdigit())
        raw = await self._call_tool_text("get_customer_fingerprint_profile", {"phone": clean_phone}, trace)
        if "no se encontró huella" in raw.lower():
            return {
                "found": False,
                "message": raw.strip(),
                "buyer_type": "Sin huella registrada",
                "risk_label": "Sin datos suficientes",
                "delivery_probability": None,
                "return_probability": None,
            }, trace
        parsed = parse_toon_key_values(raw)
        parsed["found"] = True
        return parsed, trace

    async def create_order(self, payload: dict[str, Any], dry_run: bool = True) -> tuple[dict[str, Any], list[str]]:
        if dry_run:
            fake_id = f"DRY-{uuid4().hex[:6].upper()}"
            return (
                {
                    "order_id": fake_id,
                    "status": "SIMULADA (DRY_RUN)",
                    "dry_run": True,
                    "payload": payload,
                },
                ["[DRY_RUN] create_order bloqueado (Regla #3): no se envió a Dropi"],
            )

        trace: list[str] = []
        raw = await self._call_tool_text("create_order", payload, trace)
        parsed = parse_toon_key_values(raw)
        return {
            "order_id": str(parsed.get("order_id") or parsed.get("id") or "CREADA"),
            "status": str(parsed.get("status") or "PENDIENTE"),
            "dry_run": False,
            "raw": raw[:500],
        }, trace
