"""Servicio del Escudo Anti-Devolución (RF-3)."""

import json
import math

from app.domain.models import IncomingOrder, ShieldProposal, StoreSettings
from app.domain.risk_policy import return_rate_from_shield
from app.infra.masking import mask_name, mask_name_in_text, mask_sensitive_data
from app.integrations.dropi_gateway import DropiGateway
from app.integrations.llm.base import LLMClient


SHIELD_SYSTEM_PROMPT = (
    "Eres 'Dropi Anti-Return Shield' para tiendas COD en Ecuador. "
    "Tu tarea principal es evaluar la evidencia real del perfil de Dropi y emitir el veredicto final del Escudo. "
    "Usa el historial de entregas/devoluciones, la etiqueta del comprador y el contexto de destino/flete. "
    "Riesgo alto (por ejemplo entregas inferiores a 60% o devoluciones elevadas) puede justificar RETENER; "
    "perfiles con entregas fiables y pocas devoluciones normalmente justifican APROBAR. "
    "La ausencia de historial por sí sola NO demuestra riesgo; no inventes pedidos, porcentajes ni señales de pedido fantasma. "
    "Evalúa riesgo de entrega/devolución, no calcules rentabilidad ni permitas que el precio de venta determine el veredicto. "
    "El puntaje debe ser de 0 a 100 y coherente con la decisión: RETENER requiere riesgo >= 60; APROBAR requiere riesgo < 60. "
    "Redacta también una explicación breve basada en señales concretas y un mensaje de WhatsApp amable para confirmar dirección/disponibilidad. "
    "Devuelve ÚNICAMENTE JSON válido: "
    '{"decision": "APROBAR" o "RETENER", "risk_score": 0, '
    '"reason": "análisis breve con evidencia Dropi", "whatsapp_message": "mensaje para confirmar"}'
)


def _rule_based_verdict(
    found: bool,
    delivery_probability: float | None,
    return_probability: float | None,
    risk_label: str,
) -> tuple[str, float, str]:
    if not found or (delivery_probability == 0 and return_probability == 0):
        return (
            "APROBAR",
            35.0,
            "Sin huella digital suficiente en Dropi; se aplica tasa base conservadora "
            "y se recomienda confirmar dirección por WhatsApp.",
        )

    ret_val = float(return_probability or 0.0)
    deliv_val = float(delivery_probability or 0.0)
    if ret_val >= 35.0 or (deliv_val > 0 and deliv_val < 55.0):
        return (
            "RETENER",
            min(95.0, max(62.0, round(ret_val + 15.0, 1))),
            f"Perfil '{risk_label}' con {ret_val:.0f}% de devoluciones y {deliv_val:.0f}% de entregas. "
            "Se recomienda retener y confirmar antes de despachar.",
        )
    if ret_val >= 20.0:
        return (
            "APROBAR",
            48.0,
            f"Perfil '{risk_label}' con riesgo moderado ({deliv_val:.0f}% entregas).",
        )
    return (
        "APROBAR",
        max(12.0, round(ret_val + 8.0, 1)),
        f"Comprador confiable ('{risk_label}', {deliv_val:.0f}% entregas).",
    )


async def evaluate_order_shield(
    order: IncomingOrder,
    gateway: DropiGateway,
    settings: StoreSettings,
    llm_client: LLMClient | None = None,
) -> ShieldProposal:
    """Consulta huella digital en Dropi y propone decisión + tasa de devolución (no aplica cambios)."""
    fp, trace = await gateway.get_customer_fingerprint(order.phone)

    found = bool(fp.get("found"))
    buyer_type = str(fp.get("buyer_type") or "Sin registro")
    risk_label = str(fp.get("risk_label") or "Sin datos suficientes")
    deliv_prob = fp.get("delivery_probability")
    ret_prob = fp.get("return_probability")
    masked_cust = mask_name(order.customer_name)
    default_wa = (
        f"Hola {masked_cust}, te escribimos por tu pedido de {order.draft.product_name} "
        f"por ${order.draft.total_cod:.2f} (pago contra entrega en {order.city}). "
        "¿Nos confirmas tu dirección exacta y horario de recepción para despacharlo hoy?"
    )

    if llm_client is None:
        decision, risk_score, reason = _rule_based_verdict(
            found,
            float(deliv_prob) if deliv_prob is not None else None,
            float(ret_prob) if ret_prob is not None else None,
            risk_label,
        )
        whatsapp = default_wa
        verdict_source = "REGLAS"
    else:
        evidence = {
            "dropi_profile": {
                "found": found,
                "buyer_type": buyer_type,
                "risk_label": risk_label,
                "delivery_probability": deliv_prob,
                "return_probability": ret_prob,
            },
            "order_context": {
                "province": order.state,
                "city": order.city,
                "product": order.draft.product_name,
                "quantity": order.draft.quantity,
                "total_cod_usd": order.draft.total_cod,
                "shipping_cost_usd": order.draft.shipping_cost,
            },
        }
        prompt = (
            "Emite tu propio veredicto usando estas señales verificadas. No hay nombre ni teléfono del comprador "
            "en el contexto; no intentes inferirlos.\n"
            f"Evidencia: {json.dumps(evidence, ensure_ascii=False)}"
        )
        ai_out = await llm_client.reason_json(SHIELD_SYSTEM_PROMPT, prompt)
        decision = str(ai_out.get("decision") or "").strip().upper()
        if decision not in ("APROBAR", "RETENER"):
            raise ValueError("La IA del Escudo devolvió una decisión inválida.")
        try:
            risk_score = float(ai_out["risk_score"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("La IA del Escudo no devolvió un puntaje de riesgo válido.") from exc
        if not math.isfinite(risk_score) or not 0.0 <= risk_score <= 100.0:
            raise ValueError("El puntaje de riesgo de la IA debe estar entre 0 y 100.")
        if (decision == "RETENER") != (risk_score >= 60.0):
            raise ValueError("El veredicto y el puntaje de riesgo de la IA son inconsistentes.")
        reason = str(ai_out.get("reason") or "").strip()
        whatsapp = str(ai_out.get("whatsapp_message") or "").strip()
        if not reason or not whatsapp:
            raise ValueError("La IA del Escudo debe devolver el análisis y el mensaje de WhatsApp.")
        verdict_source = "IA"

    rec_rate, rate_exp = return_rate_from_shield(risk_score, settings.base_return_rate)

    # Anonimización obligatoria (Regla #2)
    reason = mask_sensitive_data(mask_name_in_text(reason, order.customer_name))
    whatsapp = mask_sensitive_data(mask_name_in_text(whatsapp, order.customer_name))

    return ShieldProposal(
        decision=decision,  # type: ignore[arg-type]
        risk_score=risk_score,
        verdict_source=verdict_source,  # type: ignore[arg-type]
        history_found=found,
        buyer_type=buyer_type,
        risk_label=risk_label,
        delivery_probability=float(deliv_prob) if deliv_prob is not None else None,
        return_probability=float(ret_prob) if ret_prob is not None else None,
        recommended_return_rate=rec_rate,
        return_rate_explanation=rate_exp,
        reason=reason,
        whatsapp_message=whatsapp,
        source=gateway.source,
        mcp_trace=trace,
    )
