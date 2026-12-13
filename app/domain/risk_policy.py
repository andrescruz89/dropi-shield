"""Política de riesgo documentada (RF-3.3, RF-6.2, §8).

Combina el riesgo del comprador (Escudo) y el de la transportadora elegida.
Supuesto de negocio explícito (no es un dato del MCP):
- Riesgo del Escudo < 30  -> tasa base (o levemente menor: max(0.10, base * 0.85))
- Riesgo del Escudo 30-59 -> tasa base
- Riesgo del Escudo 60-79 -> max(base, 0.35)
- Riesgo del Escudo >= 80 -> max(base, 0.50)
Al combinar con la transportadora elegida (probabilidad de entrega p_c),
se toma el MAYOR riesgo entre el riesgo del Escudo y (1 - p_c) para proteger el margen.
"""


def return_rate_from_shield(risk_score: float, base_return_rate: float) -> tuple[float, str]:
    """Mapea el puntaje del Escudo (0-100) a una tasa de devolución esperada."""
    score = max(0.0, min(100.0, float(risk_score)))
    base = max(0.0, min(0.95, float(base_return_rate)))

    if score >= 80:
        rate = max(base, 0.50)
        desc = f"Escudo riesgo muy alto ({score:.0f}/100) -> tasa devolución {rate*100:.0f}%"
    elif score >= 60:
        rate = max(base, 0.35)
        desc = f"Escudo riesgo alto ({score:.0f}/100) -> tasa devolución {rate*100:.0f}%"
    elif score >= 30:
        rate = base
        desc = f"Escudo riesgo moderado ({score:.0f}/100) -> tasa base {rate*100:.0f}%"
    else:
        rate = max(0.10, round(base * 0.85, 4))
        desc = f"Escudo riesgo bajo ({score:.0f}/100) -> tasa ajustada {rate*100:.0f}%"

    return min(0.95, rate), desc


def combine_return_rates(
    base_return_rate: float,
    shield_risk_score: float | None,
    carrier_delivery_prob: float | None,
    carrier_name: str | None = None,
) -> tuple[float, str]:
    """Combina señal de Escudo y señal de transportadora tomando el escenario conservador (máximo riesgo)."""
    candidates: list[tuple[float, str]] = [(base_return_rate, f"Tasa base ({base_return_rate*100:.0f}%)")]

    if shield_risk_score is not None:
        s_rate, s_desc = return_rate_from_shield(shield_risk_score, base_return_rate)
        candidates.append((s_rate, s_desc))

    if carrier_delivery_prob is not None:
        c_rate = max(0.0, min(0.95, 1.0 - float(carrier_delivery_prob)))
        c_label = f"Transportadora {carrier_name or ''} ({c_rate*100:.0f}% dev. est.)".strip()
        candidates.append((c_rate, c_label))

    chosen_rate, chosen_desc = max(candidates, key=lambda x: x[0])
    return round(min(0.95, chosen_rate), 4), chosen_desc
