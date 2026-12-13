"""Servicio de vigilancia de precio del proveedor (RF-4.1, RF-4.8)."""

from app.domain.models import IncomingOrder, PriceCheckResult, StoreSettings
from app.domain.profitability import calculate_profitability, compute_min_sale_price
from app.integrations.dropi_gateway import DropiGateway
from app.services.catalog_service import get_store_product


async def check_supplier_price(
    order: IncomingOrder,
    gateway: DropiGateway,
    settings: StoreSettings,
) -> tuple[PriceCheckResult, dict | None, list[str]]:
    """Compara el costo configurado en tienda contra el precio vigente en Dropi."""
    d = order.draft
    store_prod = get_store_product(d.sku)
    hint = d.product_name.split()[0] if d.product_name else ""
    live, trace = await gateway.get_product_by_id(d.dropi_product_id, search_hint=hint)

    if not live:
        return (
            PriceCheckResult(
                sku=d.sku,
                dropi_product_id=d.dropi_product_id,
                product_name=d.product_name,
                configured_cost=d.unit_supplier_cost,
                live_price=None,
                status="UNAVAILABLE",
                needs_substitutes=True,
                reason="No se encontró el producto en Dropi; se recomienda buscar sustitutos.",
                source=gateway.source,
            ),
            None,
            trace,
        )

    live_price = round(float(live["supplier_price"]), 2)
    live_stock = int(live.get("stock") or 0)
    diff_usd = round(live_price - d.unit_supplier_cost, 2)
    diff_pct = round((diff_usd / d.unit_supplier_cost * 100.0), 1) if d.unit_supplier_cost > 0 else 0.0

    shipping = d.shipping_cost if d.shipping_cost is not None else settings.default_shipping_cost
    prof_with_live = calculate_profitability(
        sale_price=d.unit_sale_price,
        supplier_cost=live_price,
        shipping_cost=shipping,
        effective_return_rate=d.effective_return_rate,
        return_rate_source=d.return_rate_source,
        settings=settings,
        quantity=d.quantity,
    )
    min_sale_price = compute_min_sale_price(
        supplier_cost=live_price * d.quantity,
        shipping_cost=shipping,
        platform_fee=settings.platform_fee,
        cpa_target=settings.cpa_target,
        return_rate=d.effective_return_rate,
        return_freight_factor=settings.return_freight_factor,
        target_profit=settings.min_profit_usd,
    )

    low_margin = (prof_with_live.expected_profit is not None) and (prof_with_live.expected_profit < settings.min_profit_usd)

    if live_stock <= 0:
        status = "OUT_OF_STOCK"
        needs_subs = True
        reason = f"El producto ID {d.dropi_product_id} está sin stock en Dropi."
    elif diff_usd > 0.01:
        status = "INCREASED"
        needs_subs = True
        reason = (
            f"El proveedor subió el costo de ${d.unit_supplier_cost:.2f} a ${live_price:.2f} "
            f"(+${diff_usd:.2f} / +{diff_pct:.1f}%)."
        )
    elif diff_usd < -0.01:
        status = "DECREASED"
        needs_subs = False
        reason = (
            f"El proveedor bajó el costo de ${d.unit_supplier_cost:.2f} a ${live_price:.2f} "
            f"(${diff_usd:.2f}). Tu margen mejora."
        )
    elif low_margin:
        status = "LOW_MARGIN"
        needs_subs = True
        reason = (
            f"El precio no cambió (${live_price:.2f}), pero la utilidad esperada "
            f"(${prof_with_live.expected_profit:.2f}) está por debajo del mínimo (${settings.min_profit_usd:.2f})."
        )
    else:
        status = "UNCHANGED"
        needs_subs = False
        reason = f"Sin cambios: el costo vigente en Dropi sigue en ${live_price:.2f}."

    if store_prod and not live.get("category"):
        live["category"] = store_prod.category

    return (
        PriceCheckResult(
            sku=d.sku,
            dropi_product_id=d.dropi_product_id,
            product_name=d.product_name,
            configured_cost=d.unit_supplier_cost,
            live_price=live_price,
            live_stock=live_stock,
            diff_usd=diff_usd,
            diff_pct=diff_pct,
            status=status,  # type: ignore[arg-type]
            needs_substitutes=needs_subs,
            reason=reason,
            min_sale_price_needed=min_sale_price,
            source=gateway.source,
        ),
        live,
        trace,
    )
