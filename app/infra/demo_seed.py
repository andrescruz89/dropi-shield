"""Datos iniciales de demostración (catálogo real de Dropi con costos sembrados para la demo)."""

from app.domain.models import DropiIdHistoryEntry, StoreProduct, StoreSettings, utc_now_iso


def default_settings_dict() -> dict:
    return StoreSettings().model_dump(mode="json")


def default_products_dict() -> dict:
    now = utc_now_iso()
    products = [
        StoreProduct(
            sku="SKU-DEP-01",
            name="Depiladora Femenina 4 N 1",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/121240/1770349320Imagen%20de%20portada%20novashop%20(43).png",
            sale_price=19.90,
            dropi_product_id=121240,
            supplier_cost=4.50,  # Sembrado debajo del precio real Dropi ($7.45) para disparar RF-4 en demo
            category="Belleza",
            status="ACTIVE",
            dropi_id_history=[
                DropiIdHistoryEntry(
                    id=121240,
                    costo=4.50,
                    desde=now,
                    motivo="Configuración inicial de tienda (costo sembrado para demo)",
                )
            ],
        ),
        StoreProduct(
            sku="SKU-LAM-02",
            name="Lámpara de emergencia sander",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/103126/1750131734Imagen4.jpg",
            sale_price=29.90,
            dropi_product_id=103126,
            supplier_cost=12.50,  # Sembrado debajo del precio real Dropi ($17.00)
            category="Hogar",
            status="ACTIVE",
            dropi_id_history=[
                DropiIdHistoryEntry(
                    id=103126,
                    costo=12.50,
                    desde=now,
                    motivo="Configuración inicial de tienda (costo sembrado para demo)",
                )
            ],
        ),
        StoreProduct(
            sku="SKU-FUN-03",
            name="Stitch Funko 45cm",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/6572/1706908484Captura%20de%20Pantalla%202024-02-02%20a%20la(s)%2021.10.58.png",
            sale_price=24.90,
            dropi_product_id=6572,
            supplier_cost=11.00,
            category="Jugueteria",
            status="ACTIVE",
            dropi_id_history=[
                DropiIdHistoryEntry(id=6572, costo=11.00, desde=now, motivo="Catálogo inicial")
            ],
        ),
        StoreProduct(
            sku="SKU-AUD-04",
            name="AUDÍFONOS INALÁMBRICOS SONY SN-09",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/155279/1782169328WhatsApp%20Image%202026-06-20%20at%2011.15.37%20AM%20(2).jpeg",
            sale_price=29.90,
            dropi_product_id=155279,
            supplier_cost=14.00,
            category="Tecnologia",
            status="ACTIVE",
            dropi_id_history=[
                DropiIdHistoryEntry(id=155279, costo=14.00, desde=now, motivo="Catálogo inicial")
            ],
        ),
        StoreProduct(
            sku="SKU-REL-05",
            name="CASIO GSHOCK NEGRO MATE",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/107191/17689247801753739496Diseño%20sin%20título%20(4).png",
            sale_price=25.00,
            dropi_product_id=107191,
            supplier_cost=9.99,
            category="Moda",
            status="ACTIVE",
            dropi_id_history=[
                DropiIdHistoryEntry(id=107191, costo=9.99, desde=now, motivo="Catálogo inicial")
            ],
        ),
        StoreProduct(
            sku="SKU-PET-06",
            name="Fuente de agua para perros al aire libre",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/103669/1750480970photo_2025-06-20%2023.24.42.jpeg",
            sale_price=28.00,
            dropi_product_id=103669,
            supplier_cost=11.00,
            category="Mascotas",
            status="ACTIVE",
            dropi_id_history=[
                DropiIdHistoryEntry(id=103669, costo=11.00, desde=now, motivo="Catálogo inicial")
            ],
        ),
        StoreProduct(
            sku="SKU-LED-07",
            name="LAMPARA LED FLEXIBLE USB",
            image_url="https://d39ru7awumhhs2.cloudfront.net/ecuador/products/152331/img_6a2e5ea5c267a0.62960240_0.jpg",
            sale_price=16.90,
            dropi_product_id=152331,
            supplier_cost=4.23,
            category="Tecnologia",
            status="ACTIVE",
            dropi_id_history=[
                DropiIdHistoryEntry(id=152331, costo=4.23, desde=now, motivo="Catálogo inicial")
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
