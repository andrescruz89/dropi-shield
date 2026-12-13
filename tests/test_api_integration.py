"""Pruebas de integración de rutas FastAPI en modo SIMULATED y verificación DRY_RUN (§10.4, §12)."""

import pytest
from fastapi.testclient import TestClient

from app.infra.demo_seed import default_orders_dict, default_products_dict, default_settings_dict
from app.infra.json_store import JsonStore
from app.main import app
from app.services import stores


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """Aísla data/ en tmp_path para no tocar los JSON reales durante las pruebas."""
    p_store = JsonStore(tmp_path / "products.json", default_products_dict)
    o_store = JsonStore(tmp_path / "orders.json", default_orders_dict)
    s_store = JsonStore(tmp_path / "settings.json", default_settings_dict)
    monkeypatch.setattr(stores, "products_store", p_store)
    monkeypatch.setattr(stores, "orders_store", o_store)
    monkeypatch.setattr(stores, "settings_store", s_store)
    from app.services import catalog_service, order_service

    monkeypatch.setattr(catalog_service, "products_store", p_store)
    monkeypatch.setattr(order_service, "orders_store", o_store)
    monkeypatch.setattr(order_service, "settings_store", s_store)
    stores.ensure_data_files()


def test_full_price_increased_flow_and_dry_run():
    client = TestClient(app)

    # 1. Refrescar catálogo (SIMULATED): SKU-DEP-01 debe detectar precio cambiado (4.50 -> 7.45)
    r_ref = client.post("/api/products/refresh", json={"source": "SIMULATED"})
    assert r_ref.status_code == 200
    prods = client.get("/api/products").json()["products"]
    dep = next(p for p in prods if p["sku"] == "SKU-DEP-01")
    assert dep["status"] == "PRICE_CHANGED"
    assert dep["dropi_live_price"] == 7.45

    # 2. Crear orden del escenario "Proveedor subió el precio"
    r_ord = client.post("/api/orders", json={"preset": "price_increased"})
    assert r_ord.status_code == 200
    order = r_ord.json()["order"]
    order_id = order["id"]
    # Verificar anonimización (Regla #2)
    assert "Camila" not in order["customer_name"]
    assert "0984512309" not in order["phone"]

    # 3. Revisar proveedor -> debe proponer sustitutos reales (123381 / 132185)
    r_sup = client.post(f"/api/orders/{order_id}/supplier-check", json={"source": "SIMULATED"})
    assert r_sup.status_code == 200
    sup_data = r_sup.json()
    assert sup_data["price_check"]["status"] == "INCREASED"
    assert len(sup_data["substitutes"]) >= 1

    # 4. Aplicar el primer sustituto -> actualiza orden y catálogo (products.json)
    chosen = sup_data["substitutes"][0]
    r_app = client.post(
        f"/api/orders/{order_id}/apply",
        json={
            "action": "substitute",
            "payload": {
                **chosen,
                "live_price_old": sup_data["price_check"]["live_price"],
                "reason": chosen["similarity_reason"],
                "source": "SIMULATED",
            },
        },
    )
    assert r_app.status_code == 200
    updated_order = r_app.json()["order"]
    assert updated_order["draft"]["dropi_product_id"] == chosen["dropi_product_id"]

    prods_after = client.get("/api/products").json()["products"]
    dep_after = next(p for p in prods_after if p["sku"] == "SKU-DEP-01")
    assert dep_after["dropi_product_id"] == chosen["dropi_product_id"]
    assert len(dep_after["dropi_id_history"]) == 2

    # 5. Cotizar y elegir transportadora
    r_car = client.post(f"/api/orders/{order_id}/carriers", json={"source": "SIMULATED"})
    assert r_car.status_code == 200
    avail_carrier = next(c for c in r_car.json()["carriers"] if c["available"])
    r_app_c = client.post(
        f"/api/orders/{order_id}/apply",
        json={"action": "carrier", "payload": {**avail_carrier, "source": "SIMULATED"}},
    )
    assert r_app_c.status_code == 200

    # 6. Crear orden en modo DRY_RUN=true
    r_create = client.post(
        f"/api/orders/{order_id}/create",
        json={"source": "SIMULATED", "dry_run": True, "human_confirmed": True},
    )
    assert r_create.status_code == 200
    created = r_create.json()
    assert created["dropi_result"]["dry_run"] is True
    assert created["order"]["status"] == "CREADA"

    # 7. Restablecer demo devuelve SKU-DEP-01 al estado inicial
    r_reset = client.post("/api/demo/reset")
    assert r_reset.status_code == 200
    dep_reset = next(p for p in client.get("/api/products").json()["products"] if p["sku"] == "SKU-DEP-01")
    assert dep_reset["dropi_product_id"] == 121240
    assert dep_reset["supplier_cost"] == 4.50
