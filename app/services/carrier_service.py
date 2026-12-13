"""Servicio recomendador de transportadoras (RF-5)."""

from app.domain.carrier_scoring import score_carriers
from app.domain.models import CarrierOption, IncomingOrder, StoreSettings
from app.integrations.dropi_gateway import DropiGateway


DELIVERED_STATES = {"ENTREGADO", "DELIVERED", "FINALIZADO"}
RETURNED_STATES = {"DEVUELTO", "DEVOLUCION", "RECHAZADO", "CANCELADO", "RETURNED", "NO ENTREGADO"}


def _build_history_stats(orders: list[dict], target_city: str) -> dict[str, tuple[int, int]]:
    """Agrupa (entregados, total_finalizados) por transportadora priorizando la ciudad destino."""
    city_u = target_city.strip().upper()
    city_stats: dict[str, list[int]] = {}
    global_stats: dict[str, list[int]] = {}

    for o in orders:
        carrier = str(o.get("shipping_company") or "").strip().upper()
        status = str(o.get("status") or "").strip().upper()
        if not carrier:
            continue
        is_delivered = status in DELIVERED_STATES
        is_returned = status in RETURNED_STATES
        if not (is_delivered or is_returned):
            continue

        g = global_stats.setdefault(carrier, [0, 0])
        g[1] += 1
        if is_delivered:
            g[0] += 1

        if str(o.get("city") or "").strip().upper() == city_u:
            c = city_stats.setdefault(carrier, [0, 0])
            c[1] += 1
            if is_delivered:
                c[0] += 1

    merged: dict[str, tuple[int, int]] = {}
    for carrier, g_counts in global_stats.items():
        if carrier in city_stats and city_stats[carrier][1] > 0:
            merged[carrier] = (city_stats[carrier][0], city_stats[carrier][1])
        else:
            merged[carrier] = (g_counts[0], g_counts[1])
    return merged


async def evaluate_carriers_for_order(
    order: IncomingOrder,
    gateway: DropiGateway,
    settings: StoreSettings,
) -> tuple[list[CarrierOption], str | None, list[str]]:
    """Cotiza todas las transportadoras y calcula probabilidad suavizada + utilidad esperada."""
    d = order.draft
    trace: list[str] = []

    quotes, t1 = await gateway.quote_shipping(
        city_name=order.city,
        dropi_product_id=d.dropi_product_id,
        quantity=d.quantity,
        unit_price=d.unit_sale_price,
        variation_id=d.variation_id,
        cash_on_delivery=True,
    )
    trace.extend(t1)

    orders_hist, t2 = await gateway.list_orders(result_number=80)
    trace.extend(t2)

    stats = _build_history_stats(orders_hist, order.city)
    options, tradeoff_note = score_carriers(
        raw_quotes=quotes,
        history_stats=stats,
        sale_price=d.unit_sale_price,
        supplier_cost=d.unit_supplier_cost,
        quantity=d.quantity,
        shield_risk_score=d.shield_risk_score,
        settings=settings,
        source=gateway.source,
    )
    return options, tradeoff_note, trace
