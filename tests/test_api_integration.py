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
    order_service.clear_supplier_flow_orders()
    def no_llm(provider, api_key, model):
        assert api_key is None
        return None, provider, model or ""

    monkeypatch.setattr("app.api.orders.create_llm_client", no_llm)
    stores.ensure_data_files()


def test_price_increased_flow_and_dry_run():
    client = TestClient(app)

    # 1. Refrescar catálogo simulado: SKU-DEP-02 detecta el aumento (5.23 -> 7.45)
    r_ref = client.post("/api/products/refresh", json={"source": "SIMULATED"})
    assert r_ref.status_code == 200
    prods = client.get("/api/products").json()["products"]
    dep = next(p for p in prods if p["sku"] == "SKU-DEP-02")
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

    # 3. Revisar proveedor -> solo propone la variante con título coincidente (ID 215787)
    r_sup = client.post(f"/api/orders/{order_id}/supplier-check", json={"source": "SIMULATED"})
    assert r_sup.status_code == 200
    sup_data = r_sup.json()
    assert sup_data["price_check"]["status"] == "INCREASED"
    assert len(sup_data["substitutes"]) >= 1
    assert sup_data["substitutes"][0]["dropi_product_id"] == 215787
    assert sup_data["substitutes"][0]["similarity_score"] >= 0.55

    # 4. Aplicar el sustituto solo modifica el estado en memoria de esta orden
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
    assert updated_order["draft"]["unit_supplier_cost"] == chosen["supplier_price"]

    prods_after = client.get("/api/products").json()["products"]
    dep_after = next(p for p in prods_after if p["sku"] == "SKU-DEP-02")
    assert dep_after["dropi_product_id"] == 136655
    assert dep_after["supplier_cost"] == 5.23

    persisted_order = next(
        item for item in stores.orders_store.read()["orders"] if item["id"] == order_id
    )
    assert persisted_order["draft"]["dropi_product_id"] == 136655
    assert persisted_order["draft"]["unit_supplier_cost"] == 5.23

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

    # 7. Restablecer demo conserva únicamente los cuatro productos seleccionados
    r_reset = client.post("/api/demo/reset")
    assert r_reset.status_code == 200
    reset_products = client.get("/api/products").json()["products"]
    assert len(reset_products) == 4
    dep_reset = next(p for p in reset_products if p["sku"] == "SKU-DEP-02")
    assert dep_reset["dropi_product_id"] == 136655
    assert dep_reset["supplier_cost"] == 5.23


def test_supplier_cost_changes_stay_in_memory_and_do_not_change_json():
    client = TestClient(app)
    order = client.post("/api/orders", json={"preset": "price_increased"}).json()["order"]
    catalog_before = client.get("/api/products").json()["products"]
    orders_before = stores.orders_store.read()
    supplier = client.post(
        f"/api/orders/{order['id']}/supplier-check",
        json={"source": "SIMULATED"},
    ).json()
    live_price = supplier["price_check"]["live_price"]
    assert client.get("/api/products").json()["products"] == catalog_before
    assert stores.orders_store.read() == orders_before

    response = client.post(
        f"/api/orders/{order['id']}/apply",
        json={
            "action": "accept_new_cost",
            "payload": {
                "live_price": live_price,
                "source": "SIMULATED",
            },
        },
    )

    assert response.status_code == 200
    updated_order = response.json()["order"]
    assert updated_order["draft"]["unit_supplier_cost"] == live_price
    assert client.get("/api/orders/" + order["id"]).json()["order"]["draft"]["unit_supplier_cost"] == live_price
    assert client.get("/api/products").json()["products"] == catalog_before
    assert stores.orders_store.read() == orders_before

    persisted_order = next(
        item for item in stores.orders_store.read()["orders"] if item["id"] == order["id"]
    )
    assert persisted_order["draft"]["unit_supplier_cost"] == 5.23

    sale_change = client.post(
        f"/api/orders/{order['id']}/apply",
        json={
            "action": "update_sale_price",
            "payload": {"sale_price": 13.5, "source": "SIMULATED"},
        },
    )
    assert sale_change.status_code == 200
    assert sale_change.json()["order"]["draft"]["unit_supplier_cost"] == live_price
    persisted_order = next(
        item for item in stores.orders_store.read()["orders"] if item["id"] == order["id"]
    )
    assert persisted_order["draft"]["unit_supplier_cost"] == 5.23
    assert persisted_order["draft"]["unit_sale_price"] == 13.5


def test_shield_reports_configured_llm_failure(monkeypatch):
    class FailingLLM:
        async def reason_json(self, system, prompt):
            assert system
            assert prompt
            raise RuntimeError("LLM provider unavailable")

    def failing_client(provider, api_key, model):
        assert provider == "gemini"
        assert api_key is None
        return FailingLLM(), provider, model or ""

    monkeypatch.setattr(
        "app.api.orders.create_llm_client",
        failing_client,
    )
    client = TestClient(app)
    order = client.post("/api/orders", json={"preset": "normal"}).json()["order"]

    response = client.post(
        f"/api/orders/{order['id']}/shield",
        json={"source": "SIMULATED", "provider": "gemini"},
    )

    assert response.status_code == 502
    assert "LLM provider unavailable" in response.json()["detail"]


def test_shield_uses_ai_verdict_from_dropi_evidence(monkeypatch):
    class NoHistoryGateway:
        source = "SIMULATED"

        async def get_customer_fingerprint(self, phone):
            assert phone == "0991234567"
            return {
                "found": False,
                "buyer_type": "Sin historial",
                "risk_label": "Sin datos suficientes",
                "delivery_probability": None,
                "return_probability": None,
            }, ["[SIMULADO] get_customer_fingerprint_profile"]

    class ShieldLLM:
        async def reason_json(self, system, prompt):
            assert "veredicto final" in system
            assert '"found": false' in prompt
            assert '"shipping_cost_usd": 14.0' in prompt
            assert "0991234567" not in prompt
            return {
                "decision": "RETENER",
                "risk_score": 68,
                "reason": "Sin historial verificable y con flete alto, confirma disponibilidad antes del despacho.",
                "whatsapp_message": "Hola, ¿nos confirmas tu dirección y disponibilidad para recibir y pagar?",
            }

    settings = stores.settings_store.read()
    settings["default_shipping_cost"] = 14.0
    stores.settings_store.write(settings)
    monkeypatch.setattr("app.api.orders.get_gateway", lambda source: NoHistoryGateway())
    monkeypatch.setattr(
        "app.api.orders.create_llm_client",
        lambda provider, api_key, model: (ShieldLLM(), provider, model or ""),
    )
    client = TestClient(app)
    order = client.post(
        "/api/orders",
        json={
            "customer_name": "Cliente de prueba",
            "phone": "0991234567",
            "state": "Santa Elena",
            "city": "Muey",
            "sku": "SKU-BOX-04",
        },
    ).json()["order"]

    response = client.post(
        f"/api/orders/{order['id']}/shield",
        json={"source": "SIMULATED", "provider": "gemini"},
    )

    assert response.status_code == 200, response.text
    proposal = response.json()["proposal"]
    assert proposal["decision"] == "RETENER"
    assert proposal["risk_score"] == 68
    assert proposal["verdict_source"] == "IA"
    assert proposal["history_found"] is False
    assert proposal["reason"].startswith("Sin historial verificable")


def test_shield_marks_deterministic_verdict_when_ai_is_unavailable():
    client = TestClient(app)
    order = client.post("/api/orders", json={"preset": "normal"}).json()["order"]

    response = client.post(
        f"/api/orders/{order['id']}/shield",
        json={"source": "SIMULATED"},
    )

    assert response.status_code == 200
    assert response.json()["proposal"]["verdict_source"] == "REGLAS"


def test_manual_order_saves_province_and_city():
    client = TestClient(app)
    response = client.post(
        "/api/orders",
        json={
            "customer_name": "Cliente de prueba",
            "phone": "0991234567",
            "state": "Santa Elena",
            "city": "Muey",
            "sku": "SKU-DEP-02",
        },
    )

    assert response.status_code == 200
    order = response.json()["order"]
    assert order["state"] == "Santa Elena"
    assert order["city"] == "Muey"


def test_supplier_check_does_not_recommend_low_similarity_items(monkeypatch):
    class LowSimilarityLLM:
        async def reason_json(self, system, prompt):
            assert "títulos" in system
            assert "215787" in prompt
            return {
                "rankings": [
                    {"id": 215787, "similarity_score": 0.04, "reason": "Título y función diferentes"},
                ]
            }

    def low_similarity_client(provider, api_key, model):
        assert provider == "gemini"
        assert api_key is None
        return LowSimilarityLLM(), provider, model or ""

    monkeypatch.setattr(
        "app.api.orders.create_llm_client",
        low_similarity_client,
    )
    client = TestClient(app)
    order = client.post("/api/orders", json={"preset": "price_increased"}).json()["order"]

    response = client.post(
        f"/api/orders/{order['id']}/supplier-check",
        json={"source": "SIMULATED", "provider": "gemini"},
    )

    assert response.status_code == 200
    assert response.json()["substitutes"] == []
