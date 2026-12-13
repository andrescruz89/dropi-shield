"""Servicio del Escudo Anti-Devolución (RF-3)."""

import json

from app.domain.models import IncomingOrder, ShieldProposal, StoreSettings
from app.domain.risk_policy import return_rate_from_shield
from app.infra.masking import mask_name, mask_name_in_text, mask_sensitive_data
from app.integrations.dropi_gateway import DropiGateway
from app.integrations.llm.base import LLMClient


SHIELD_SYSTEM_PROMPT = (
    "Eres 'Dropi Anti-Return Shield' para tiendas COD en Ecuador. "
    "Analiza el perfil de huella digital del comprador y redacta una explicación breve y un mensaje de WhatsApp "
    "amable para confirmar dirección y pago contra entrega. "
    "Si no hay huella o delivery/return son 0, NO lo marques como riesgoso por falta de historial. "
    "Devuelve ÚNICAMENTE JSON válido: "
    '{"reason": "...", "whatsapp_message": "..."}'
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

    # Regla determinista de riesgo según la huella real de Dropi
    if not found or (deliv_prob == 0 and ret_prob == 0):
        risk_score = 35.0
        decision = "APROBAR"
        default_reason = (
            "Sin huella digital suficiente en Dropi; se aplica tasa base conservadora "
            "y se recomienda confirmar dirección por WhatsApp."
        )
    else:
        ret_val = float(ret_prob or 0.0)
        deliv_val = float(deliv_prob or 0.0)
        if ret_val >= 35.0 or (deliv_val > 0 and deliv_val < 55.0):
            risk_score = min(95.0, max(62.0, round(ret_val + 15.0, 1)))
            decision = "RETENER"
            default_reason = (
                f"Perfil '{risk_label}' con {ret_val:.0f}% de devoluciones y {deliv_val:.0f}% de entregas. "
                "Se recomienda retener y confirmar antes de despachar."
            )
        elif ret_val >= 20.0:
            risk_score = 48.0
            decision = "APROBAR"
            default_reason = f"Perfil '{risk_label}' con riesgo moderado ({deliv_val:.0f}% entregas)."
        else:
            risk_score = max(12.0, round(ret_val + 8.0, 1))
            decision = "APROBAR"
            default_reason = f"Comprador confiable ('{risk_label}', {deliv_val:.0f}% entregas)."

    masked_cust = mask_name(order.customer_name)
    default_wa = (
        f"Hola {masked_cust}, te escribimos por tu pedido de {order.draft.product_name} "
        f"por ${order.draft.total_cod:.2f} (pago contra entrega en {order.city}). "
        "¿Nos confirmas tu dirección exacta y horario de recepción para despacharlo hoy?"
    )

    reason = default_reason
    whatsapp = default_wa

    if llm_client is not None:
        try:
            prompt = (
                f"Ciudad: {order.city}\nProducto: {order.draft.product_name}\n"
                f"Total COD: ${order.draft.total_cod:.2f}\n"
                f"Huella Dropi: {json.dumps(fp, ensure_ascii=False)}\n"
                f"Decisión preliminar: {decision} (score {risk_score}/100)"
            )
            ai_out = await llm_client.reason_json(SHIELD_SYSTEM_PROMPT, prompt)
            if ai_out.get("reason"):
                reason = str(ai_out["reason"])
            if ai_out.get("whatsapp_message"):
                whatsapp = str(ai_out["whatsapp_message"])
        except Exception:
            pass

    rec_rate, rate_exp = return_rate_from_shield(risk_score, settings.base_return_rate)

    # Anonimización obligatoria (Regla #2)
    reason = mask_sensitive_data(mask_name_in_text(reason, order.customer_name))
    whatsapp = mask_sensitive_data(mask_name_in_text(whatsapp, order.customer_name))

    return ShieldProposal(
        decision=decision,  # type: ignore[arg-type]
        risk_score=risk_score,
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
