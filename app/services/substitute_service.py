"""Servicio de búsqueda y ranking de sustitutos (RF-4.2 a RF-4.7)."""

import json
import re

from app.domain.models import IncomingOrder, PriceCheckResult, StoreSettings, SubstituteCandidate
from app.domain.profitability import calculate_profitability
from app.integrations.dropi_gateway import DropiGateway
from app.integrations.llm.base import LLMClient
from app.services.catalog_service import get_store_product


SIMILARITY_SYSTEM_PROMPT = (
    "Evalúa la similitud funcional y comercial entre un producto original de e-commerce y candidatos de reemplazo. "
    "Devuelve ÚNICAMENTE un JSON válido: "
    '{"rankings": [{"id": 123, "similarity_score": 0.85, "reason": "explicación breve en español"}]}'
)


def _token_similarity(name_a: str, name_b: str) -> float:
    tokens_a = {t for t in re.findall(r"[a-záéíóúñ0-9]+", name_a.lower()) if len(t) > 2}
    tokens_b = {t for t in re.findall(r"[a-záéíóúñ0-9]+", name_b.lower()) if len(t) > 2}
    if not tokens_a or not tokens_b:
        return 0.3
    inter = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return round(min(0.95, max(0.35, 0.35 + 0.60 * (inter / union))), 2)


async def find_substitute_candidates(
    order: IncomingOrder,
    price_check: PriceCheckResult,
    live_product: dict | None,
    gateway: DropiGateway,
    settings: StoreSettings,
    llm_client: LLMClient | None = None,
) -> tuple[list[SubstituteCandidate], list[str]]:
    """Busca en Dropi hasta 3 sustitutos más baratos, con stock y calculados con rentabilidad determinista."""
    trace: list[str] = []
    store_prod = get_store_product(order.draft.sku)
    category = (live_product or {}).get("category") or (store_prod.category if store_prod else "")

    pool, t1 = await gateway.list_products(category=category or None, page_size=40, start_data=0)
    trace.extend(t1)

    if len(pool) < 2:
        first_word = order.draft.product_name.split()[0] if order.draft.product_name else ""
        pool2, t2 = await gateway.list_products(search=first_word, page_size=30, start_data=0)
        trace.extend(t2)
        seen = {int(p["id"]) for p in pool}
        for item in pool2:
            if int(item["id"]) not in seen:
                pool.append(item)

    reference_price = price_check.live_price if price_check.live_price is not None else order.draft.unit_supplier_cost

    # Filtros deterministas (RF-4.2)
    filtered = [
        p
        for p in pool
        if int(p["id"]) != int(order.draft.dropi_product_id)
        and int(p.get("stock") or 0) > 0
        and float(p.get("supplier_price") or 999999) < reference_price
    ]

    if not filtered:
        return [], trace

    # Ranking de similitud con IA (o respaldo determinista si no hay API key)
    ai_scores: dict[int, tuple[float, str]] = {}
    if llm_client is not None:
        try:
            short_pool = [
                {"id": p["id"], "name": p["name"], "category": p.get("category", "")}
                for p in filtered[:12]
            ]
            prompt = (
                f"Producto original: {order.draft.product_name} (categoría: {category})\n"
                f"Candidatos: {json.dumps(short_pool, ensure_ascii=False)}"
            )
            ai_out = await llm_client.reason_json(SIMILARITY_SYSTEM_PROMPT, prompt)
            for r in ai_out.get("rankings", []):
                ai_scores[int(r["id"])] = (
                    max(0.0, min(1.0, float(r.get("similarity_score", 0.5)))),
                    str(r.get("reason") or "Misma categoría y uso similar"),
                )
        except Exception:
            pass

    shipping = order.draft.shipping_cost if order.draft.shipping_cost is not None else settings.default_shipping_cost
    candidates: list[SubstituteCandidate] = []

    for p in filtered:
        pid = int(p["id"])
        sim_score, sim_reason = ai_scores.get(
            pid,
            (_token_similarity(order.draft.product_name, p["name"]), f"Misma categoría ({p.get('category') or category})"),
        )
        sup_price = round(float(p["supplier_price"]), 2)
        savings = round(reference_price - sup_price, 2)

        prof = calculate_profitability(
            sale_price=order.draft.unit_sale_price,
            supplier_cost=sup_price,
            shipping_cost=shipping,
            effective_return_rate=order.draft.effective_return_rate,
            return_rate_source=order.draft.return_rate_source,
            settings=settings,
            quantity=order.draft.quantity,
        )

        var_id = None
        if p.get("variations"):
            in_stock_vars = [v for v in p["variations"] if int(v.get("stock") or 0) > 0]
            if in_stock_vars:
                var_id = int(in_stock_vars[0]["id"])

        candidates.append(
            SubstituteCandidate(
                dropi_product_id=pid,
                variation_id=var_id,
                name=str(p["name"]),
                category=str(p.get("category") or category),
                image_url=str(p.get("image_url") or ""),
                supplier_price=sup_price,
                suggested_price=p.get("suggested_price"),
                stock=int(p.get("stock") or 0),
                similarity_score=round(sim_score, 2),
                similarity_reason=sim_reason,
                savings_vs_live_usd=savings,
                expected_profit=prof.expected_profit,
                margin_pct=prof.margin_pct,
                recommended=False,
            )
        )

    candidates.sort(key=lambda c: (-(c.expected_profit or -999999), -c.similarity_score))
    top3 = candidates[:3]
    eligible = [c for c in top3 if c.similarity_score >= settings.similarity_threshold]
    if eligible:
        eligible[0].recommended = True
    elif top3:
        top3[0].recommended = True

    return top3, trace
