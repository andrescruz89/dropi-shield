"""Servicio de catálogo de la tienda (RF-1)."""

from app.domain.models import StoreProduct, utc_now_iso
from app.integrations.dropi_gateway import DropiGateway
from app.services.stores import products_store


def list_store_products() -> list[StoreProduct]:
    data = products_store.read()
    return [StoreProduct.model_validate(p) for p in data.get("products", [])]


def get_store_product(sku: str) -> StoreProduct | None:
    for p in list_store_products():
        if p.sku == sku:
            return p
    return None


def save_store_products(products: list[StoreProduct]) -> None:
    products_store.write(
        {
            "schema_version": 1,
            "products": [p.model_dump(mode="json") for p in products],
        }
    )


async def refresh_catalog_from_dropi(gateway: DropiGateway) -> tuple[list[StoreProduct], list[str]]:
    """Consulta precios y stock vigentes en Dropi y actualiza el estado de cada producto (RF-1.4)."""
    products = list_store_products()
    trace: list[str] = []
    live_items, t1 = await gateway.list_products(search="", page_size=100, start_data=0)
    trace.extend(t1)
    by_id = {int(item["id"]): item for item in live_items}

    now = utc_now_iso()
    for p in products:
        live = by_id.get(int(p.dropi_product_id))
        if not live:
            live, t_one = await gateway.get_product_by_id(p.dropi_product_id, search_hint=p.name.split()[0])
            trace.extend(t_one)
        if live:
            p.dropi_live_price = round(float(live["supplier_price"]), 2)
            p.dropi_live_stock = int(live.get("stock") or 0)
            p.last_checked_at = now
            if p.dropi_live_stock <= 0:
                p.status = "OUT_OF_STOCK"
            elif abs(p.dropi_live_price - p.supplier_cost) > 0.01:
                p.status = "PRICE_CHANGED"
            else:
                p.status = "ACTIVE"

    save_store_products(products)
    return products, trace


def update_product_fields(
    sku: str,
    supplier_cost: float | None = None,
    sale_price: float | None = None,
) -> StoreProduct:
    products = list_store_products()
    target: StoreProduct | None = None
    for p in products:
        if p.sku == sku:
            if supplier_cost is not None:
                p.supplier_cost = round(float(supplier_cost), 2)
            if sale_price is not None:
                p.sale_price = round(float(sale_price), 2)
            if p.dropi_live_price is not None:
                p.status = "PRICE_CHANGED" if abs(p.dropi_live_price - p.supplier_cost) > 0.01 else "ACTIVE"
            target = p
            break
    if not target:
        raise KeyError(f"Producto {sku} no encontrado")
    save_store_products(products)
    return target
