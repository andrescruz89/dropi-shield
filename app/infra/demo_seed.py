"""Datos iniciales de demostración basados en el catálogo Dropi confirmado."""

from app.domain.models import DropiIdHistoryEntry, StoreProduct, StoreSettings, utc_now_iso


def default_settings_dict() -> dict:
    return StoreSettings().model_dump(mode="json")


def default_products_dict() -> dict:
    now = utc_now_iso()
    products = [
        StoreProduct(
            sku="SKU-BOL-01",
            name="BOLSO LONCHERA TERMICA",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/166117/db4d8bd9-f2f6-49b3-b4e3-85b53844e53d.gif",
            sale_price=15.00,
            dropi_product_id=166117,
            supplier_cost=10.50,
            dropi_live_price=10.50,
            dropi_live_stock=99,
            last_checked_at=now,
            category="Hogar",
            dropi_id_history=[
                DropiIdHistoryEntry(
                    id=166117,
                    costo=10.50,
                    desde=now,
                    motivo="Producto seleccionado del catálogo Dropi MCP",
                )
            ],
        ),
        StoreProduct(
            sku="SKU-DEP-02",
            name="Depiladora 2en1 Ceja Y Facial Recargable",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/136655/1775145623Imagen%20de%20portada%20Wondrous%20Group%20(1).gif",
            sale_price=12.99,
            dropi_product_id=136655,
            supplier_cost=5.23,
            dropi_live_price=5.23,
            dropi_live_stock=254,
            last_checked_at=now,
            category="Moda",
            dropi_id_history=[
                DropiIdHistoryEntry(
                    id=136655,
                    costo=5.23,
                    desde=now,
                    motivo="Producto seleccionado del catálogo Dropi MCP",
                )
            ],
        ),
        StoreProduct(
            sku="SKU-ALM-03",
            name="ALMOHADA ERGONOMICA CERVICAL ORTOPEDICA",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/215690/e7e601fb-021f-4402-a60a-3470dab69a14.png",
            sale_price=20.00,
            dropi_product_id=215690,
            supplier_cost=19.00,
            dropi_live_price=19.00,
            dropi_live_stock=185,
            last_checked_at=now,
            category="Hogar",
            dropi_id_history=[
                DropiIdHistoryEntry(
                    id=215690,
                    costo=19.00,
                    desde=now,
                    motivo="Producto seleccionado del catálogo Dropi MCP",
                )
            ],
        ),
        StoreProduct(
            sku="SKU-BOX-04",
            name="Panel de Boxeo Cuadrado Infantil",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/83284/8fd1f28d-0466-4a42-996e-a0c9a8563c52.webp",
            sale_price=25.00,
            dropi_product_id=83284,
            supplier_cost=15.00,
            dropi_live_price=15.00,
            dropi_live_stock=275,
            last_checked_at=now,
            category="Hogar",
            dropi_id_history=[
                DropiIdHistoryEntry(
                    id=83284,
                    costo=15.00,
                    desde=now,
                    motivo="Producto seleccionado del catálogo Dropi MCP",
                )
            ],
        ),
    ]
    return {
        "schema_version": 1,
        "products": [p.model_dump(mode="json") for p in products],
    }


def default_orders_dict() -> dict:
    return {
        "schema_version": 1,
        "orders": [],
    }
