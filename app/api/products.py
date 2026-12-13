"""Rutas de catálogo de productos de la tienda (RF-1)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.domain.profitability import calculate_profitability
from app.services.catalog_service import (
    list_store_products,
    refresh_catalog_from_dropi,
    update_product_fields,
)
from app.services.order_service import load_settings
from app.services.stores import get_gateway

router = APIRouter(prefix="/api/products", tags=["products"])


class RefreshRequest(BaseModel):
    source: str = "REAL_MCP"


class ProductPatchRequest(BaseModel):
    supplier_cost: float | None = Field(default=None, ge=0)
    sale_price: float | None = Field(default=None, gt=0)


@router.get("")
def get_products():
    settings = load_settings()
    products = list_store_products()
    enriched = []
    for p in products:
        d = p.model_dump(mode="json")
        gross_margin = round(p.sale_price - p.supplier_cost, 2)
        prof = calculate_profitability(
            sale_price=p.sale_price,
            supplier_cost=p.supplier_cost,
            shipping_cost=settings.default_shipping_cost,
            effective_return_rate=settings.base_return_rate,
            return_rate_source=f"Tasa base ({settings.base_return_rate*100:.0f}%)",
            settings=settings,
        )
        d["gross_margin_usd"] = gross_margin
        d["expected_profit_est"] = prof.expected_profit
        if p.dropi_live_price is not None:
            d["price_diff_usd"] = round(p.dropi_live_price - p.supplier_cost, 2)
            d["price_diff_pct"] = (
                round((d["price_diff_usd"] / p.supplier_cost) * 100.0, 1)
                if p.supplier_cost > 0
                else 0.0
            )
        else:
            d["price_diff_usd"] = None
            d["price_diff_pct"] = None
        enriched.append(d)
    return {"products": enriched}


@router.post("/refresh")
async def refresh_products(req: RefreshRequest | None = None):
    source = (req.source if req else "REAL_MCP")
    gateway = get_gateway(source)
    try:
        products, trace = await refresh_catalog_from_dropi(gateway)
        return {"source": gateway.source, "mcp_trace": trace, "count": len(products)}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"No se pudo refrescar desde Dropi ({gateway.source}): {exc}")


@router.patch("/{sku}")
def patch_product(sku: str, req: ProductPatchRequest):
    try:
        updated = update_product_fields(sku, supplier_cost=req.supplier_cost, sale_price=req.sale_price)
        return {"product": updated.model_dump(mode="json")}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
