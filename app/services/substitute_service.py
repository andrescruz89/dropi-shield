"""Servicio de búsqueda y ranking de sustitutos (RF-4.2 a RF-4.7)."""

import json
import re
import unicodedata

from app.domain.models import IncomingOrder, PriceCheckResult, StoreSettings, SubstituteCandidate
from app.domain.profitability import calculate_profitability
from app.integrations.dropi_gateway import DropiGateway
from app.integrations.llm.base import LLMClient
from app.services.catalog_service import get_store_product


SIMILARITY_SYSTEM_PROMPT = (
    "Compara cuidadosamente los títulos y la función del producto original con cada candidato. "
    "No consideres suficiente que coincidan solo la categoría o el precio. "
    "Da puntuación 0 a productos con títulos y usos claramente distintos y no los incluyas como sustitutos. "
    "Devuelve ÚNICAMENTE un JSON válido: "
    '{"rankings": [{"id": 123, "similarity_score": 0.85, "reason": "explicación breve en español"}]}'
)


def _title_tokens(name: str) -> set[str]:
    normalized = unicodedata.normalize("NFD", name.lower())
    normalized = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    tokens = {token for token in re.findall(r"[a-z0-9]+", normalized) if len(token) > 2}
    normalized_tokens = set()
    for token in tokens:
        if len(token) > 5 and token.endswith(("a", "o")):
            token = token[:-1]
        if len(token) > 5 and token.endswith("s"):
            token = token[:-1]
        normalized_tokens.add(token)
    return normalized_tokens


def _token_similarity(name_a: str, name_b: str) -> float:
    tokens_a = _title_tokens(name_a)
    tokens_b = _title_tokens(name_b)
    if not tokens_a or not tokens_b:
        return 0.0
    intersection = len(tokens_a & tokens_b)
    if not intersection:
        return 0.0
    dice = 2 * intersection / (len(tokens_a) + len(tokens_b))
    return round(min(0.95, 0.35 + 0.60 * dice), 2)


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
    title_tokens = sorted(_title_tokens(order.draft.product_name), key=len, reverse=True)
    searches = list(dict.fromkeys((order.draft.product_name.strip(), title_tokens[0] if title_tokens else "")))
    pool: list[dict] = []
    seen: set[int] = set()
    for search in searches:
        if not search:
            continue
        items, item_trace = await gateway.list_products(search=search, page_size=40, start_data=0)
        trace.extend(item_trace)
        for item in items:
            product_id = int(item["id"])
            if product_id not in seen:
                pool.append(item)
                seen.add(product_id)

    if len(pool) < 12 and category:
        category_items, category_trace = await gateway.list_products(
            category=category,
            page_size=40,
            start_data=0,
        )
        trace.extend(category_trace)
        for item in category_items:
            product_id = int(item["id"])
            if product_id not in seen:
                pool.append(item)
                seen.add(product_id)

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

    filtered.sort(
        key=lambda product: (
            -_token_similarity(order.draft.product_name, str(product.get("name") or "")),
            float(product.get("supplier_price") or 999999),
        )
    )

    # Ranking de similitud con IA (o respaldo determinista si no hay API key)
    ai_scores: dict[int, tuple[float, str]] = {}
    if llm_client is not None:
        short_pool = [
            {"id": p["id"], "name": p["name"], "category": p.get("category", "")}
            for p in filtered[:20]
        ]
        prompt = (
            f"Producto original: {order.draft.product_name} (categoría: {category})\n"
            f"Umbral mínimo para considerar sustituto: {settings.similarity_threshold}. "
            "Devuelve puntuación de 0 a 1 y solo considera similitud real de título y uso.\n"
            f"Candidatos: {json.dumps(short_pool, ensure_ascii=False)}"
        )
        ai_out = await llm_client.reason_json(SIMILARITY_SYSTEM_PROMPT, prompt)
        for r in ai_out.get("rankings", []):
            ai_scores[int(r["id"])] = (
                max(0.0, min(1.0, float(r.get("similarity_score", 0.5)))),
                str(r.get("reason") or "Misma categoría y uso similar"),
            )

    shipping = order.draft.shipping_cost if order.draft.shipping_cost is not None else settings.default_shipping_cost
    candidates: list[SubstituteCandidate] = []

    for p in filtered:
        pid = int(p["id"])
        title_score = _token_similarity(order.draft.product_name, p["name"])
        sim_score, sim_reason = ai_scores.get(
            pid,
            (title_score, f"Coincidencia de título ({p.get('category') or category})"),
        )
        if llm_client is not None:
            sim_score = min(sim_score, title_score)
        if sim_score < settings.similarity_threshold:
            continue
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

    candidates.sort(key=lambda c: (-c.similarity_score, -(c.expected_profit or -999999)))
    top3 = candidates[:3]
    if top3:
        top3[0].recommended = True

    return top3, trace
