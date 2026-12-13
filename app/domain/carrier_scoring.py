"""Puntuación bayesiana y ranking de transportadoras (RF-5, §8)."""

from app.domain.models import CarrierOption, DataSource, StoreSettings
from app.domain.profitability import calculate_profitability
from app.domain.risk_policy import combine_return_rates


def smoothed_delivery_probability(
    delivered: int,
    total: int,
    prior_rate: float,
    prior_weight: float,
) -> float:
    """p_c = (entregadas_c + alpha) / (total_c + alpha + beta)."""
    alpha = prior_rate * prior_weight
    beta = (1.0 - prior_rate) * prior_weight
    return (delivered + alpha) / (total + alpha + beta)


def score_carriers(
    raw_quotes: list[dict],
    history_stats: dict[str, tuple[int, int]],
    sale_price: float,
    supplier_cost: float,
    quantity: int,
    shield_risk_score: float | None,
    settings: StoreSettings,
    source: DataSource,
) -> tuple[list[CarrierOption], str | None]:
    """Evalúa cada transportadora con probabilidad suavizada y utilidad esperada."""
    options: list[CarrierOption] = []

    for q in raw_quotes:
        name = str(q.get("carrier") or q.get("carrier_name") or "Desconocida").strip()
        key = name.upper()
        delivered, total = history_stats.get(key, (0, 0))
        p_c = smoothed_delivery_probability(
            delivered=delivered,
            total=total,
            prior_rate=settings.carrier_prior_rate,
            prior_weight=settings.carrier_prior_weight,
        )

        if total >= settings.min_carrier_samples * 2:
            confidence = "ALTA"
            conf_detail = f"Muestra de {total} pedidos ({delivered} entregados)"
        elif total >= settings.min_carrier_samples:
            confidence = "MEDIA"
            conf_detail = f"Muestra de {total} pedidos ({delivered} entregados)"
        else:
            confidence = "BAJA"
            conf_detail = (
                f"Muestra insuficiente ({total} pedidos); usa previo {settings.carrier_prior_rate*100:.0f}%"
            )

        shipping_cost = q.get("shipping_cost")
        available = shipping_cost is not None and not q.get("error")
        expected_profit = None
        margin_pct = None

        if available:
            eff_r, r_src = combine_return_rates(
                base_return_rate=settings.base_return_rate,
                shield_risk_score=shield_risk_score,
                carrier_delivery_prob=p_c,
                carrier_name=name,
            )
            prof = calculate_profitability(
                sale_price=sale_price,
                supplier_cost=supplier_cost,
                shipping_cost=float(shipping_cost),
                effective_return_rate=eff_r,
                return_rate_source=r_src,
                settings=settings,
                quantity=quantity,
            )
            expected_profit = prof.expected_profit
            margin_pct = prof.margin_pct

        options.append(
            CarrierOption(
                carrier_id=q.get("carrier_id"),
                carrier_name=name,
                shipping_cost=round(float(shipping_cost), 2) if shipping_cost is not None else None,
                service=str(q.get("service") or ""),
                available=available,
                unavailable_reason=q.get("error"),
                delivered_count=delivered,
                total_samples=total,
                delivery_probability=round(p_c, 4),
                confidence=confidence,
                confidence_detail=conf_detail,
                expected_profit=expected_profit,
                margin_pct=margin_pct,
                source=source,
            )
        )

    available_opts = [o for o in options if o.available and o.expected_profit is not None]
    tradeoff_note = None

    if available_opts:
        best_profit = max(available_opts, key=lambda o: o.expected_profit or -999999)
        best_prob = max(available_opts, key=lambda o: (o.delivery_probability, o.expected_profit or -999999))
        best_profit.is_best_profit = True
        best_prob.is_best_probability = True

        if best_profit.carrier_name != best_prob.carrier_name:
            cost_diff = (best_prob.shipping_cost or 0.0) - (best_profit.shipping_cost or 0.0)
            prob_diff_pts = round((best_prob.delivery_probability - best_profit.delivery_probability) * 100, 1)
            if cost_diff >= 0:
                tradeoff_note = (
                    f"{best_prob.carrier_name} cuesta ${cost_diff:.2f} más de flete que "
                    f"{best_profit.carrier_name}, pero tiene +{prob_diff_pts:.1f} pts de entrega estimada."
                )
            else:
                tradeoff_note = (
                    f"{best_prob.carrier_name} tiene +{prob_diff_pts:.1f} pts de entrega estimada que "
                    f"{best_profit.carrier_name}."
                )

    options.sort(key=lambda o: (not o.available, -(o.expected_profit or -999999)))
    return options, tradeoff_note
