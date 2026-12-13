"""Implementación simulada de DropiGateway (respaldo sin conexión, claramente rotulado SIMULATED)."""

from typing import Any
from uuid import uuid4

from app.domain.models import DataSource
from app.integrations.dropi_gateway import DropiGateway


SIMULATED_DROPI_CATALOG: list[dict[str, Any]] = [
    {
        "id": 121240,
        "name": "Depiladora Femenina 4 N 1",
        "supplier_price": 7.45,
        "suggested_price": 12.99,
        "stock": 121,
        "categories": ["Belleza", "Hogar", "Tecnologia"],
        "category": "Belleza",
        "image_url": "https://d39ru7awumhhs2.cloudfront.net/ecuador/products/121240/1770349320Imagen%20de%20portada%20novashop%20(43).png",
        "variations": [],
        "type": "SIMPLE",
    },
    {
        "id": 123381,
        "name": "Depilador 2 en 1 Portátil Doble Cabeza",
        "supplier_price": 5.46,
        "suggested_price": 14.99,
        "stock": 68,
        "categories": ["Belleza"],
        "category": "Belleza",
        "image_url": "https://d39ru7awumhhs2.cloudfront.net/ecuador/products/123381/1768255078Depilador%20De%20Mujer%202%20En%201.jpeg",
        "variations": [],
        "type": "SIMPLE",
    },
    {
        "id": 132185,
        "name": "Tratamiento Colágeno Fortalecer Pestañas",
        "supplier_price": 2.25,
        "suggested_price": 15.0,
        "stock": 44,
        "categories": ["Belleza"],
        "category": "Belleza",
        "image_url": "https://d39ru7awumhhs2.cloudfront.net/ecuador/products/132185/1772555283NAR%20DROP.jpg",
        "variations": [],
        "type": "SIMPLE",
    },
    {
        "id": 103126,
        "name": "Lámpara de emergencia sander",
        "supplier_price": 17.0,
        "suggested_price": 25.0,
        "stock": 360,
        "categories": ["Hogar", "Tecnologia"],
        "category": "Hogar",
        "image_url": "https://d39ru7awumhhs2.cloudfront.net/ecuador/products/103126/1750131734Imagen4.jpg",
        "variations": [],
        "type": "SIMPLE",
    },
    {
        "id": 152331,
        "name": "LAMPARA LED FLEXIBLE USB",
        "supplier_price": 4.23,
        "suggested_price": 19.0,
        "stock": 534,
        "categories": ["Tecnologia", "Hogar"],
        "category": "Tecnologia",
        "image_url": "https://d39ru7awumhhs2.cloudfront.net/ecuador/products/152331/img_6a2e5ea5c267a0.62960240_0.jpg",
        "variations": [],
        "type": "SIMPLE",
    },
    {
        "id": 6572,
        "name": "Stitch Funko 45cm",
        "supplier_price": 11.0,
        "suggested_price": 20.0,
        "stock": 100,
        "categories": ["Jugueteria"],
        "category": "Jugueteria",
        "image_url": "https://d39ru7awumhhs2.cloudfront.net/ecuador/products/6572/1706908484Captura%20de%20Pantalla%202024-02-02%20a%20la(s)%2021.10.58.png",
        "variations": [],
        "type": "SIMPLE",
    },
    {
        "id": 155279,
        "name": "AUDÍFONOS INALÁMBRICOS SONY SN-09",
        "supplier_price": 14.0,
        "suggested_price": 25.0,
        "stock": 123,
        "categories": ["Tecnologia"],
        "category": "Tecnologia",
        "image_url": "https://d39ru7awumhhs2.cloudfront.net/ecuador/products/155279/1782169328WhatsApp%20Image%202026-06-20%20at%2011.15.37%20AM%20(2).jpeg",
        "variations": [],
        "type": "SIMPLE",
    },
    {
        "id": 107191,
        "name": "CASIO GSHOCK NEGRO MATE",
        "supplier_price": 9.99,
        "suggested_price": 24.0,
        "stock": 199,
        "categories": ["Moda"],
        "category": "Moda",
        "image_url": "https://d39ru7awumhhs2.cloudfront.net/ecuador/products/107191/17689247801753739496Diseño%20sin%20título%20(4).png",
        "variations": [],
        "type": "SIMPLE",
    },
    {
        "id": 103669,
        "name": "Fuente de agua para perros al aire libre",
        "supplier_price": 11.0,
        "suggested_price": 30.0,
        "stock": 97,
        "categories": ["Mascotas", "Hogar"],
        "category": "Mascotas",
        "image_url": "https://d39ru7awumhhs2.cloudfront.net/ecuador/products/103669/1750480970photo_2025-06-20%2023.24.42.jpeg",
        "variations": [],
        "type": "SIMPLE",
    },
]

SIMULATED_CARRIERS = [
    {"id": 2, "name": "SERVIENTREGA"},
    {"id": 4, "name": "GINTRACOM"},
    {"id": 1, "name": "LAARCOURIER"},
    {"id": 3, "name": "VELOCES"},
]

SIMULATED_ORDERS = [
    {"order_id": "8415771", "status": "ENTREGADO", "city": "GUAYAQUIL", "shipping_company": "SERVIENTREGA"},
    {"order_id": "8415772", "status": "ENTREGADO", "city": "GUAYAQUIL", "shipping_company": "SERVIENTREGA"},
    {"order_id": "8415773", "status": "ENTREGADO", "city": "GUAYAQUIL", "shipping_company": "SERVIENTREGA"},
    {"order_id": "8415774", "status": "ENTREGADO", "city": "GUAYAQUIL", "shipping_company": "SERVIENTREGA"},
    {"order_id": "8415775", "status": "ENTREGADO", "city": "GUAYAQUIL", "shipping_company": "SERVIENTREGA"},
    {"order_id": "8415776", "status": "DEVUELTO", "city": "GUAYAQUIL", "shipping_company": "SERVIENTREGA"},
    {"order_id": "8415777", "status": "ENTREGADO", "city": "GUAYAQUIL", "shipping_company": "GINTRACOM"},
    {"order_id": "8415778", "status": "DEVUELTO", "city": "GUAYAQUIL", "shipping_company": "GINTRACOM"},
    {"order_id": "8415779", "status": "DEVUELTO", "city": "GUAYAQUIL", "shipping_company": "GINTRACOM"},
    {"order_id": "8415780", "status": "ENTREGADO", "city": "GUAYAQUIL", "shipping_company": "LAARCOURIER"},
    {"order_id": "8415781", "status": "ENTREGADO", "city": "GUAYAQUIL", "shipping_company": "LAARCOURIER"},
    {"order_id": "8415782", "status": "ENTREGADO", "city": "QUITO", "shipping_company": "SERVIENTREGA"},
]


class SimulatedDropiGateway(DropiGateway):
    """Gateway de respaldo con datos de ejemplo basados en el snapshot real."""

    source: DataSource = "SIMULATED"

    async def list_tools(self) -> list[str]:
        return ["list_products", "quote_shipping", "list_carriers", "list_orders", "get_customer_fingerprint_profile"]

    async def list_products(
        self,
        search: str = "",
        category: str | None = None,
        page_size: int = 30,
        start_data: int = 0,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        items = list(SIMULATED_DROPI_CATALOG)
        if category:
            cat_l = category.lower().strip()
            items = [p for p in items if any(cat_l in c.lower() for c in p["categories"])]
        if search:
            q = search.lower().strip()
            items = [p for p in items if q in p["name"].lower()]
        return items[start_data : start_data + page_size], ["[SIMULADO] list_products"]

    async def get_product_by_id(self, dropi_product_id: int, search_hint: str = "") -> tuple[dict[str, Any] | None, list[str]]:
        for p in SIMULATED_DROPI_CATALOG:
            if p["id"] == int(dropi_product_id):
                return dict(p), ["[SIMULADO] get_product_by_id"]
        return None, ["[SIMULADO] get_product_by_id (no encontrado)"]

    async def list_carriers(self) -> tuple[list[dict[str, Any]], list[str]]:
        return list(SIMULATED_CARRIERS), ["[SIMULADO] list_carriers"]

    async def resolve_city(self, city_name: str) -> tuple[dict[str, Any] | None, list[str]]:
        return {"id": 732, "department_id": 44, "name": city_name.upper(), "cod_dane": "201001002001", "zip_code": "1", "state": "GUAYAS"}, ["[SIMULADO] search_cities"]

    async def quote_shipping(
        self,
        city_name: str,
        dropi_product_id: int,
        quantity: int,
        unit_price: float,
        variation_id: int | None = None,
        cash_on_delivery: bool = True,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        is_quito_or_remote = city_name.strip().lower() not in ("guayaquil", "daule", "samborondon")
        base_add = 1.10 if is_quito_or_remote else 0.0
        quotes = [
            {"carrier_id": 4, "carrier": "GINTRACOM", "shipping_cost": round(3.40 + base_add, 2), "service": "Estándar"},
            {"carrier_id": 2, "carrier": "SERVIENTREGA", "shipping_cost": round(4.60 + base_add, 2), "service": "Nacional COD"},
            {"carrier_id": 1, "carrier": "LAARCOURIER", "shipping_cost": round(4.10 + base_add, 2), "service": "Express"},
            {"carrier_id": 3, "carrier": "VELOCES", "shipping_cost": None, "error": "Sin cobertura COD en esta zona"},
        ]
        return quotes, ["[SIMULADO] quote_shipping"]

    async def list_orders(self, result_number: int = 50) -> tuple[list[dict[str, Any]], list[str]]:
        return list(SIMULATED_ORDERS[:result_number]), ["[SIMULADO] list_orders"]

    async def get_customer_fingerprint(self, phone: str) -> tuple[dict[str, Any], list[str]]:
        digits = "".join(ch for ch in phone if ch.isdigit())
        if digits.endswith("0000") or digits.endswith("9999"):
            return {
                "found": True,
                "buyer_type": "Comprador de alto riesgo (simulado)",
                "risk_label": "Riesgo Alto",
                "delivery_probability": 32.0,
                "return_probability": 58.0,
            }, ["[SIMULADO] get_customer_fingerprint_profile"]
        return {
            "found": True,
            "buyer_type": "Comprador frecuente confiable (simulado)",
            "risk_label": "Riesgo Bajo",
            "delivery_probability": 88.0,
            "return_probability": 9.0,
        }, ["[SIMULADO] get_customer_fingerprint_profile"]

    async def create_order(self, payload: dict[str, Any], dry_run: bool = True) -> tuple[dict[str, Any], list[str]]:
        fake_id = f"{'DRY' if dry_run else 'SIM'}-{uuid4().hex[:6].upper()}"
        return {
            "order_id": fake_id,
            "status": "SIMULADA (DRY_RUN)" if dry_run else "SIMULADA",
            "dry_run": dry_run,
            "payload": payload,
        }, ["[SIMULADO] create_order"]
