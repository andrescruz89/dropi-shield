"""Gestión de cambios sobre OrderDraft con bitácora textual y deshacer (RF-7)."""

from uuid import uuid4

from app.domain.models import (
    ChangeLogEntry,
    DataSource,
    IncomingOrder,
    StoreSettings,
)
from app.domain.profitability import calculate_profitability
from app.domain.risk_policy import combine_return_rates


def recompute_order_profitability(order: IncomingOrder, settings: StoreSettings) -> None:
    """Recalcula effective_return_rate, total_cod y current_profitability del borrador."""
    d = order.draft
    eff_rate, rate_src = combine_return_rates(
        base_return_rate=settings.base_return_rate,
        shield_risk_score=d.shield_risk_score,
        carrier_delivery_prob=d.carrier_delivery_prob,
        carrier_name=d.carrier_name,
    )
    d.effective_return_rate = eff_rate
    d.return_rate_source = rate_src
    d.total_cod = round(d.unit_sale_price * d.quantity, 2)

    order.current_profitability = calculate_profitability(
        sale_price=d.unit_sale_price,
        supplier_cost=d.unit_supplier_cost,
        shipping_cost=d.shipping_cost,
        effective_return_rate=eff_rate,
        return_rate_source=rate_src,
        settings=settings,
        quantity=d.quantity,
    )


def apply_shield_result(
    order: IncomingOrder,
    decision: str,
    risk_score: float,
    reason: str,
    whatsapp_message: str,
    source: DataSource,
    settings: StoreSettings,
) -> ChangeLogEntry:
    snapshot = order.draft.model_dump()
    prev_profit = order.current_profitability.expected_profit

    order.draft.shield_decision = decision  # type: ignore[assignment]
    order.draft.shield_risk_score = risk_score
    order.draft.shield_reason = reason
    order.draft.shield_whatsapp = whatsapp_message
    if decision == "RETENER":
        order.status = "EN_REVISION"
    elif order.status == "RECIBIDA":
        order.status = "LISTA"

    recompute_order_profitability(order, settings)
    new_profit = order.current_profitability.expected_profit

    msg = (
        f"El escudo marcó riesgo {risk_score:.0f}/100 ({decision}): "
        f"se aplicó tasa de devolución del {order.draft.effective_return_rate*100:.0f}% en el cálculo."
    )
    if prev_profit is not None and new_profit is not None:
        msg += f" Utilidad esperada: ${prev_profit:.2f} → ${new_profit:.2f}."

    entry = ChangeLogEntry(
        entry_id=uuid4().hex[:8],
        change_type="SHIELD",
        before_summary=f"Sin evaluación (tasa {snapshot['effective_return_rate']*100:.0f}%)",
        after_summary=f"{decision} ({risk_score:.0f}/100, tasa {order.draft.effective_return_rate*100:.0f}%)",
        message=msg,
        reason=reason,
        source=source,
        previous_snapshot={
            "draft": snapshot,
            "status": "RECIBIDA",
        },
    )
    order.changelog.append(entry)
    return entry


def apply_supplier_substitute(
    order: IncomingOrder,
    new_dropi_id: int,
    new_name: str,
    new_cost: float,
    new_variation_id: int | None,
    live_price_old: float,
    reason: str,
    source: DataSource,
    settings: StoreSettings,
) -> ChangeLogEntry:
    snapshot = order.draft.model_dump()
    old_id = order.draft.dropi_product_id
    old_cost = order.draft.unit_supplier_cost
    prev_profit = order.current_profitability.expected_profit

    order.draft.dropi_product_id = new_dropi_id
    order.draft.product_name = new_name
    order.draft.unit_supplier_cost = new_cost
    order.draft.variation_id = new_variation_id

    recompute_order_profitability(order, settings)
    new_profit = order.current_profitability.expected_profit
    savings_vs_live = max(0.0, live_price_old - new_cost)

    msg = (
        f"Tu proveedor cobraba ${live_price_old:.2f} por el ID {old_id} (tenías configurado ${old_cost:.2f}). "
        f"Se cambió al ID {new_dropi_id} ({new_name}) con costo ${new_cost:.2f} "
        f"(ahorro de ${savings_vs_live:.2f} frente al precio vigente)."
    )
    if prev_profit is not None and new_profit is not None:
        msg += f" Tu utilidad esperada pasó de ${prev_profit:.2f} a ${new_profit:.2f}."

    entry = ChangeLogEntry(
        entry_id=uuid4().hex[:8],
        change_type="SUPPLIER_SUBSTITUTE",
        before_summary=f"ID {old_id} (${old_cost:.2f})",
        after_summary=f"ID {new_dropi_id} (${new_cost:.2f})",
        message=msg,
        reason=reason,
        source=source,
        previous_snapshot={"draft": snapshot, "status": order.status},
    )
    order.changelog.append(entry)
    return entry


def apply_supplier_cost_sync(
    order: IncomingOrder,
    live_price: float,
    reason: str,
    source: DataSource,
    settings: StoreSettings,
) -> ChangeLogEntry:
    snapshot = order.draft.model_dump()
    old_cost = order.draft.unit_supplier_cost
    prev_profit = order.current_profitability.expected_profit

    order.draft.unit_supplier_cost = live_price
    recompute_order_profitability(order, settings)
    new_profit = order.current_profitability.expected_profit

    msg = f"Se mantuvo el producto ID {order.draft.dropi_product_id} y se actualizó el costo de ${old_cost:.2f} a ${live_price:.2f}."
    if prev_profit is not None and new_profit is not None:
        msg += f" Utilidad esperada: ${prev_profit:.2f} → ${new_profit:.2f}."

    entry = ChangeLogEntry(
        entry_id=uuid4().hex[:8],
        change_type="SUPPLIER_COST_SYNC",
        before_summary=f"Costo ${old_cost:.2f}",
        after_summary=f"Costo ${live_price:.2f}",
        message=msg,
        reason=reason,
        source=source,
        previous_snapshot={"draft": snapshot, "status": order.status},
    )
    order.changelog.append(entry)
    return entry


def apply_sale_price_change(
    order: IncomingOrder,
    new_sale_price: float,
    reason: str,
    source: DataSource,
    settings: StoreSettings,
) -> ChangeLogEntry:
    snapshot = order.draft.model_dump()
    old_price = order.draft.unit_sale_price
    prev_profit = order.current_profitability.expected_profit

    order.draft.unit_sale_price = new_sale_price
    recompute_order_profitability(order, settings)
    new_profit = order.current_profitability.expected_profit

    msg = f"Se ajustó el precio de venta de ${old_price:.2f} a ${new_sale_price:.2f}."
    if prev_profit is not None and new_profit is not None:
        msg += f" Utilidad esperada: ${prev_profit:.2f} → ${new_profit:.2f}."

    entry = ChangeLogEntry(
        entry_id=uuid4().hex[:8],
        change_type="SALE_PRICE",
        before_summary=f"Venta ${old_price:.2f}",
        after_summary=f"Venta ${new_sale_price:.2f}",
        message=msg,
        reason=reason,
        source=source,
        previous_snapshot={"draft": snapshot, "status": order.status},
    )
    order.changelog.append(entry)
    return entry


def apply_carrier_choice(
    order: IncomingOrder,
    carrier_id: int | None,
    carrier_name: str,
    shipping_cost: float,
    delivery_prob: float,
    confidence: str,
    source: DataSource,
    settings: StoreSettings,
) -> ChangeLogEntry:
    snapshot = order.draft.model_dump()
    old_carrier = order.draft.carrier_name or "Sin asignar"
    old_prob = order.draft.carrier_delivery_prob
    prev_profit = order.current_profitability.expected_profit

    order.draft.carrier_id = carrier_id
    order.draft.carrier_name = carrier_name
    order.draft.shipping_cost = shipping_cost
    order.draft.carrier_delivery_prob = delivery_prob
    order.draft.carrier_confidence = confidence

    recompute_order_profitability(order, settings)
    new_profit = order.current_profitability.expected_profit

    prob_pct = delivery_prob * 100.0
    delta_prob = f" (+{(delivery_prob - old_prob)*100:.1f}% entrega)" if old_prob is not None else f" ({prob_pct:.1f}% entrega est., confianza {confidence})"
    msg = f"Se usará la transportadora {carrier_name} (flete ${shipping_cost:.2f}){delta_prob}."
    if prev_profit is not None and new_profit is not None:
        msg += f" Tu utilidad esperada pasó de ${prev_profit:.2f} a ${new_profit:.2f}."

    entry = ChangeLogEntry(
        entry_id=uuid4().hex[:8],
        change_type="CARRIER",
        before_summary=old_carrier,
        after_summary=f"{carrier_name} (${shipping_cost:.2f})",
        message=msg,
        reason=f"Selección de transportadora ({confidence})",
        source=source,
        previous_snapshot={"draft": snapshot, "status": order.status},
    )
    order.changelog.append(entry)
    return entry


def undo_last_change(order: IncomingOrder, settings: StoreSettings) -> ChangeLogEntry | None:
    """Deshace el último cambio si la orden aún no ha sido creada en Dropi."""
    if order.status == "CREADA" or not order.changelog:
        return None
    last = order.changelog.pop()
    snap = last.previous_snapshot or {}
    if "draft" in snap:
        order.draft = order.draft.model_validate(snap["draft"])
    if "status" in snap:
        order.status = snap["status"]
    recompute_order_profitability(order, settings)
    return last
