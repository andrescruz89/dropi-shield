"""Motor determinista de rentabilidad (§8 del documento de requerimientos).

Reglas fijas:
- Cálculos en precisión completa; redondeo a 2 decimales solo en la presentación.
- Si falta un dato necesario (precio o flete), devuelve calculable=False con motivo.
- El LLM jamás calcula dinero.
"""

from app.domain.models import ProfitabilityAssumptions, ProfitabilityResult, StoreSettings


def compute_min_sale_price(
    supplier_cost: float,
    shipping_cost: float,
    platform_fee: float,
    cpa_target: float,
    return_rate: float,
    return_freight_factor: float,
    target_profit: float,
) -> float | None:
    """P_min = C + S + F + (T + A + r * L_dev) / (1 - r)."""
    if return_rate >= 0.95 or return_rate < 0:
        return None
    l_dev = shipping_cost * (1.0 + return_freight_factor)
    raw = supplier_cost + shipping_cost + platform_fee + (target_profit + cpa_target + return_rate * l_dev) / (1.0 - return_rate)
    return round(raw, 2)


def calculate_profitability(
    sale_price: float | None,
    supplier_cost: float | None,
    shipping_cost: float | None,
    effective_return_rate: float,
    return_rate_source: str,
    settings: StoreSettings,
    quantity: int = 1,
) -> ProfitabilityResult:
    """Calcula la rentabilidad esperada de una orden con las fórmulas de §8."""
    if sale_price is None or sale_price <= 0:
        return ProfitabilityResult(calculable=False, reason="Falta precio de venta válido.")
    if supplier_cost is None or supplier_cost < 0:
        return ProfitabilityResult(calculable=False, reason="Falta costo de proveedor válido.")
    if shipping_cost is None or shipping_cost < 0:
        return ProfitabilityResult(calculable=False, reason="Falta cotización de flete para calcular utilidad.")

    r = max(0.0, min(0.95, float(effective_return_rate)))
    p_total = float(sale_price) * quantity
    c_total = float(supplier_cost) * quantity
    s = float(shipping_cost)
    f = float(settings.platform_fee)
    k = float(settings.return_freight_factor)
    a = float(settings.cpa_target)

    u_ent = p_total - c_total - s - f
    l_dev = s * (1.0 + k)
    e_before_ads = (1.0 - r) * u_ent - r * l_dev
    e_after_ads = e_before_ads - a

    margin_pct = (e_after_ads / p_total * 100.0) if p_total > 0 else 0.0
    max_tolerable_r = (u_ent / (u_ent + l_dev)) if (u_ent > 0 and (u_ent + l_dev) > 0) else 0.0

    min_price = compute_min_sale_price(
        supplier_cost=c_total,
        shipping_cost=s,
        platform_fee=f,
        cpa_target=a,
        return_rate=r,
        return_freight_factor=k,
        target_profit=settings.min_profit_usd,
    )

    return ProfitabilityResult(
        calculable=True,
        sale_price=round(p_total, 2),
        supplier_cost=round(c_total, 2),
        shipping_cost=round(s, 2),
        platform_fee=round(f, 2),
        effective_return_rate=round(r, 4),
        utility_if_delivered=round(u_ent, 2),
        loss_if_returned=round(l_dev, 2),
        expected_profit_before_ads=round(e_before_ads, 2),
        expected_profit=round(e_after_ads, 2),
        margin_pct=round(margin_pct, 2),
        max_cpa=round(e_before_ads, 2),
        max_tolerable_return_rate=round(max_tolerable_r, 4),
        min_sale_price_for_target=min_price,
        assumptions=ProfitabilityAssumptions(
            base_return_rate=settings.base_return_rate,
            effective_return_rate=round(r, 4),
            return_rate_source=return_rate_source,
            return_freight_factor=k,
            platform_fee=f,
            cpa_target=a,
        ),
    )
