"""Servicio de ciclo de vida de órdenes entrantes, borrador, bitácora y creación (RF-2, RF-7, RF-8)."""

import random
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from app.domain.models import IncomingOrder, OrderDraft, StoreSettings
from app.domain.order_draft import (
    apply_carrier_choice,
    apply_sale_price_change,
    apply_shield_result,
    apply_supplier_cost_sync,
    apply_supplier_substitute,
    recompute_order_profitability,
    undo_last_change,
)
from app.domain.profitability import calculate_profitability
from app.integrations.dropi_gateway import DropiGateway
from app.services.catalog_service import get_store_product, list_store_products
from app.services.stores import orders_store, settings_store


@dataclass
class SupplierFlowOrder:
    persisted_snapshot: IncomingOrder
    current: IncomingOrder


_supplier_flow_orders: dict[str, SupplierFlowOrder] = {}
_SUPPLIER_CHANGE_TYPES = {"SUPPLIER_COST_SYNC", "SUPPLIER_SUBSTITUTE"}


RANDOM_CUSTOMERS = [
    ("Mateo Villavicencio", "0991234567", "Guayaquil", "GUAYAS", "Av. Francisco de Orellana Mz 12"),
    ("Valeria Zambrano", "0987654321", "Quito", "PICHINCHA", "Av. Amazonas N34-120"),
    ("Carlos Mendoza", "0998877665", "Cuenca", "AZUAY", "Calle Larga 8-45"),
]


def load_settings() -> StoreSettings:
    return StoreSettings.model_validate(settings_store.read())


def save_settings(settings: StoreSettings) -> StoreSettings:
    settings_store.write(settings.model_dump(mode="json"))
    return settings


def list_orders() -> list[IncomingOrder]:
    data = orders_store.read()
    orders = [IncomingOrder.model_validate(o) for o in data.get("orders", [])]
    persisted_ids = {order.id for order in orders}
    for index, order in enumerate(orders):
        state = _supplier_flow_orders.get(order.id)
        if state:
            orders[index] = state.current.model_copy(deep=True)
    orders.extend(
        state.current.model_copy(deep=True)
        for order_id, state in _supplier_flow_orders.items()
        if order_id not in persisted_ids
    )
    return orders


def get_order(order_id: str) -> IncomingOrder | None:
    state = _supplier_flow_orders.get(order_id)
    if state:
        return state.current.model_copy(deep=True)
    for o in list_orders():
        if o.id == order_id:
            return o
    return None


def _save_orders(orders: list[IncomingOrder]) -> None:
    orders_store.write({"schema_version": 1, "orders": [o.model_dump(mode="json") for o in orders]})


def upsert_order(order: IncomingOrder) -> IncomingOrder:
    state = _supplier_flow_orders.get(order.id)
    persisted_order = order
    if state:
        state.current = order.model_copy(deep=True)
        persisted_order = order.model_copy(deep=True)
        baseline_draft = state.persisted_snapshot.draft
        persisted_order.draft.sku = baseline_draft.sku
        persisted_order.draft.product_name = baseline_draft.product_name
        persisted_order.draft.dropi_product_id = baseline_draft.dropi_product_id
        persisted_order.draft.variation_id = baseline_draft.variation_id
        persisted_order.draft.unit_supplier_cost = baseline_draft.unit_supplier_cost
        persisted_change_ids = {
            entry.entry_id for entry in state.persisted_snapshot.changelog
        }
        persisted_order.changelog = [
            entry
            for entry in persisted_order.changelog
            if entry.entry_id in persisted_change_ids
            or entry.change_type not in _SUPPLIER_CHANGE_TYPES
        ]
        recompute_order_profitability(persisted_order, load_settings())

    orders_data = orders_store.read()
    orders = [
        IncomingOrder.model_validate(item)
        for item in orders_data.get("orders", [])
    ]
    replaced = False
    has_changes = True
    for idx, existing in enumerate(orders):
        if existing.id == order.id:
            if existing.model_dump(mode="json") == persisted_order.model_dump(mode="json"):
                has_changes = False
            else:
                orders[idx] = persisted_order
            replaced = True
            break
    if not replaced:
        orders.insert(0, persisted_order)
    if has_changes:
        _save_orders(orders)
    return order


def clear_supplier_flow_orders() -> None:
    _supplier_flow_orders.clear()


def _begin_supplier_flow(order: IncomingOrder) -> None:
    if order.id not in _supplier_flow_orders:
        snapshot = order.model_copy(deep=True)
        _supplier_flow_orders[order.id] = SupplierFlowOrder(
            persisted_snapshot=snapshot,
            current=snapshot.model_copy(deep=True),
        )


def create_incoming_order(
    customer_name: str,
    phone: str,
    city: str,
    sku: str,
    quantity: int = 1,
    address: str = "Av. Principal y Calle 10",
    state: str = "",
    unit_sale_price_override: float | None = None,
    scenario_tag: str | None = None,
) -> IncomingOrder:
    settings = load_settings()
    prod = get_store_product(sku)
    if not prod:
        raise ValueError(f"SKU '{sku}' no existe en el catálogo de la tienda.")

    sale_price = float(unit_sale_price_override) if unit_sale_price_override else prod.sale_price
    draft = OrderDraft(
        sku=prod.sku,
        product_name=prod.name,
        dropi_product_id=prod.dropi_product_id,
        variation_id=prod.variation_id,
        quantity=quantity,
        unit_sale_price=sale_price,
        unit_supplier_cost=prod.supplier_cost,
        shipping_cost=settings.default_shipping_cost,
        effective_return_rate=settings.base_return_rate,
        return_rate_source=f"Tasa base ({settings.base_return_rate*100:.0f}%)",
        total_cod=round(sale_price * quantity, 2),
    )
    orig_prof = calculate_profitability(
        sale_price=draft.unit_sale_price,
        supplier_cost=draft.unit_supplier_cost,
        shipping_cost=draft.shipping_cost,
        effective_return_rate=draft.effective_return_rate,
        return_rate_source=draft.return_rate_source,
        settings=settings,
        quantity=draft.quantity,
    )

    order = IncomingOrder(
        id=f"ORD-{uuid4().hex[:6].upper()}",
        status="RECIBIDA",
        scenario_tag=scenario_tag,
        customer_name=customer_name.strip(),
        phone=phone.strip(),
        address=address.strip() or "Av. Principal y Calle 10",
        city=city.strip(),
        state=state.strip(),
        draft=draft,
        original_draft=draft.model_copy(deep=True),
        original_profitability=orig_prof,
        current_profitability=orig_prof.model_copy(deep=True),
    )
    return upsert_order(order)


def create_preset_order(preset: str) -> IncomingOrder:
    """Crea una orden aleatoria o uno de los 5 escenarios predefinidos de RF-2.2."""
    p = (preset or "random").lower().strip()
    if p == "normal":
        return create_incoming_order(
            customer_name="Andrea Cevallos",
            phone="0991234567",
            city="Guayaquil",
            state="GUAYAS",
            sku="SKU-BOL-01",
            quantity=1,
            scenario_tag="Escenario 1: Orden normal",
        )
    if p == "price_increased":
        return create_incoming_order(
            customer_name="Camila Paredes",
            phone="0984512309",
            city="Muey",
            state="Santa Elena",
            sku="SKU-DEP-02",
            quantity=1,
            scenario_tag="Escenario 2: Proveedor subió el precio",
        )
    if p == "high_risk":
        return create_incoming_order(
            customer_name="Juan Fantasma",
            phone="0990009999",
            city="Quito",
            state="PICHINCHA",
            sku="SKU-BOX-04",
            quantity=1,
            scenario_tag="Escenario 3: Comprador de riesgo alto",
        )
    if p == "carrier_tradeoff":
        return create_incoming_order(
            customer_name="Sofía León",
            phone="0993322110",
            city="Guayaquil",
            state="GUAYAS",
            sku="SKU-ALM-03",
            quantity=1,
            scenario_tag="Escenario 4: Flete barato vs. entrega segura",
        )
    if p == "low_margin":
        return create_incoming_order(
            customer_name="Diego Torres",
            phone="0981122334",
            city="Quito",
            state="PICHINCHA",
            sku="SKU-ALM-03",
            quantity=1,
            unit_sale_price_override=20.00,
            scenario_tag="Escenario 5: Margen por debajo del mínimo",
        )

    # Aleatoria
    products = list_store_products()
    prod = random.choice(products)
    cust_name, phone, city, state, addr = random.choice(RANDOM_CUSTOMERS)
    return create_incoming_order(
        customer_name=cust_name,
        phone=phone,
        city=city,
        state=state,
        address=addr,
        sku=prod.sku,
        quantity=1,
        scenario_tag="Orden aleatoria",
    )


def apply_proposal_to_order(order_id: str, action: str, payload: dict[str, Any]) -> IncomingOrder:
    order = get_order(order_id)
    if not order:
        raise KeyError("Orden no encontrada.")
    if order.status == "CREADA":
        raise ValueError("La orden ya fue creada en Dropi y no admite más cambios.")

    settings = load_settings()
    source = payload.get("source", "SIMULATED")

    if action == "shield":
        apply_shield_result(
            order=order,
            decision=payload["decision"],
            risk_score=float(payload["risk_score"]),
            reason=str(payload["reason"]),
            whatsapp_message=str(payload.get("whatsapp_message") or ""),
            source=source,
            settings=settings,
        )
    elif action == "substitute":
        _begin_supplier_flow(order)
        new_id = int(payload["dropi_product_id"])
        new_cost = float(payload["supplier_price"])
        new_name = str(payload["name"])
        new_var = payload.get("variation_id")
        live_old = float(payload.get("live_price_old") or order.draft.unit_supplier_cost)
        reason = str(payload.get("reason") or "Sustitución de proveedor más rentable")
        apply_supplier_substitute(
            order=order,
            new_dropi_id=new_id,
            new_name=new_name,
            new_cost=new_cost,
            new_variation_id=new_var,
            live_price_old=live_old,
            reason=reason,
            source=source,
            settings=settings,
        )
    elif action == "accept_new_cost":
        _begin_supplier_flow(order)
        live_price = float(payload["live_price"])
        apply_supplier_cost_sync(
            order=order,
            live_price=live_price,
            reason="El administrador decidió mantener el producto y aceptar el costo vigente",
            source=source,
            settings=settings,
        )
    elif action == "update_sale_price":
        new_price = float(payload["sale_price"])
        apply_sale_price_change(
            order=order,
            new_sale_price=new_price,
            reason="Ajuste de precio de venta para proteger el margen",
            source=source,
            settings=settings,
        )
    elif action == "carrier":
        apply_carrier_choice(
            order=order,
            carrier_id=payload.get("carrier_id"),
            carrier_name=str(payload["carrier_name"]),
            shipping_cost=float(payload["shipping_cost"]),
            delivery_prob=float(payload["delivery_probability"]),
            confidence=str(payload.get("confidence") or "BAJA"),
            source=source,
            settings=settings,
        )
    else:
        raise ValueError(f"Acción desconocida: {action}")

    return upsert_order(order)


def undo_order(order_id: str) -> IncomingOrder:
    order = get_order(order_id)
    if not order:
        raise KeyError("Orden no encontrada.")
    if order.status == "CREADA":
        raise ValueError("No se puede deshacer una orden ya creada.")
    settings = load_settings()
    undone = undo_last_change(order, settings)
    if not undone:
        raise ValueError("No hay cambios para deshacer.")
    return upsert_order(order)


def build_dropi_create_payload(order: IncomingOrder) -> dict[str, Any]:
    """Construye el payload exacto para `create_order` de Dropi MCP."""
    parts = order.customer_name.strip().split(maxsplit=1)
    first_name = parts[0] if parts else "Cliente"
    surname = parts[1] if len(parts) > 1 else "Dropi"
    prod_entry: dict[str, Any] = {
        "id": order.draft.dropi_product_id,
        "price": order.draft.unit_sale_price,
        "quantity": order.draft.quantity,
    }
    if order.draft.variation_id:
        prod_entry["variation_id"] = order.draft.variation_id

    payload: dict[str, Any] = {
        "name": first_name,
        "surname": surname,
        "dir": order.address,
        "state": order.state or "GUAYAS",
        "city": order.city,
        "phone": order.phone,
        "rate_type": "CON RECAUDO",
        "shop_order_id": order.id,
        "products": [prod_entry],
    }
    if order.draft.carrier_id is not None:
        payload["distribution_company_id"] = int(order.draft.carrier_id)
    return payload


async def create_order_in_dropi(
    order_id: str,
    gateway: DropiGateway,
    dry_run: bool,
    human_confirmed: bool,
    ignore_shield_warning: bool,
    idempotency_key: str | None = None,
) -> tuple[IncomingOrder, dict[str, Any], list[str]]:
    order = get_order(order_id)
    if not order:
        raise KeyError("Orden no encontrada.")
    if order.status == "CREADA":
        return order, {"order_id": order.dropi_order_id, "status": order.dropi_order_status, "idempotent_replay": True}, []
    if idempotency_key and order.idempotency_key == idempotency_key and order.dropi_order_id:
        return order, {"order_id": order.dropi_order_id, "status": order.dropi_order_status, "idempotent_replay": True}, []

    if order.status == "EN_REVISION" and not ignore_shield_warning:
        raise ValueError("La orden está EN_REVISION por el Escudo. Debes confirmar explícitamente ignorar la advertencia.")
    if not dry_run and not human_confirmed:
        raise ValueError("En modo real se requiere confirmación humana explícita antes de crear la orden en Dropi.")

    payload = build_dropi_create_payload(order)
    res, trace = await gateway.create_order(payload, dry_run=dry_run)

    order.dropi_order_id = str(res.get("order_id"))
    order.dropi_order_status = str(res.get("status"))
    order.dry_run_created = bool(res.get("dry_run", dry_run))
    order.idempotency_key = idempotency_key or uuid4().hex
    order.status = "CREADA"
    upsert_order(order)
    return order, res, trace
