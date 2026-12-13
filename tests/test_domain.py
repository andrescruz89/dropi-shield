"""Pruebas unitarias obligatorias del dominio y parser TOON (§10.4)."""

import asyncio

import pytest

from app.domain.carrier_scoring import score_carriers, smoothed_delivery_probability
from app.domain.models import IncomingOrder, OrderDraft, StoreSettings
from app.domain.order_draft import (
    apply_carrier_choice,
    apply_shield_result,
    apply_supplier_substitute,
    undo_last_change,
)
from app.domain.profitability import calculate_profitability, compute_min_sale_price
from app.domain.risk_policy import combine_return_rates, return_rate_from_shield
from app.config import resolve_model
from app.integrations.dropi_mcp import McpDropiGateway
from app.integrations.toon_parser import parse_toon_products, parse_toon_tabular
from app.services.substitute_service import _token_similarity
from app.services.substitute_service import _token_similarity


def test_profitability_formulas():
    s = StoreSettings(base_return_rate=0.20, return_freight_factor=1.0, platform_fee=0.0, cpa_target=2.0, min_profit_usd=2.0)
    res = calculate_profitability(
        sale_price=25.0,
        supplier_cost=10.0,
        shipping_cost=4.5,
        effective_return_rate=0.20,
        return_rate_source="Base 20%",
        settings=s,
        quantity=1,
    )
    assert res.calculable is True
    assert res.utility_if_delivered == 10.50
    assert res.loss_if_returned == 9.00
    # E = 0.8 * 10.5 - 0.2 * 9.0 = 8.4 - 1.8 = 6.60
    assert res.expected_profit_before_ads == 6.60
    assert res.expected_profit == 4.60
    assert res.max_cpa == 6.60
    assert res.min_sale_price_for_target == compute_min_sale_price(10.0, 4.5, 0.0, 2.0, 0.20, 1.0, 2.0)


def test_llm_model_defaults_and_override():
    assert resolve_model("gemini") == "gemini-4-hydrogen"
    assert resolve_model("anthropic") == "claude-sonnet-5-5"
    assert resolve_model("gemini", "gemini-4-neon") == "gemini-4-neon"


def test_title_similarity_rejects_unrelated_products():
    assert _token_similarity("Depiladora Femenina 4 N 1", "Depilador 2 en 1 portátil") >= 0.55
    assert _token_similarity("Depiladora Femenina 4 N 1", "Soporte Adhesivo Multiuso") == 0.0


def test_title_similarity_rejects_unrelated_products():
    assert _token_similarity("Depiladora Femenina 4 N 1", "Depilador 2 en 1 portátil") >= 0.55
    assert _token_similarity("Depiladora Femenina 4 N 1", "Soporte Adhesivo Multiuso") == 0.0


def test_profitability_missing_shipping_not_calculable():
    s = StoreSettings()
    res = calculate_profitability(25.0, 10.0, None, 0.20, "Base", s)
    assert res.calculable is False
    assert res.expected_profit is None


def test_risk_policy_conservative_max():
    rate, _ = return_rate_from_shield(72, 0.20)
    assert rate == 0.35
    comb, _ = combine_return_rates(0.20, shield_risk_score=72, carrier_delivery_prob=0.85, carrier_name="SERVIENTREGA")
    assert comb == 0.35  # max(0.35 escudo, 0.15 transportadora)


def test_carrier_scoring_and_tradeoff():
    s = StoreSettings(min_carrier_samples=5, carrier_prior_rate=0.80, carrier_prior_weight=10.0)
    p_low = smoothed_delivery_probability(2, 10, 0.80, 10.0)
    assert round(p_low, 2) == 0.50
    quotes = [
        {"carrier_id": 4, "carrier": "GINTRACOM", "shipping_cost": 2.0},
        {"carrier_id": 2, "carrier": "SERVIENTREGA", "shipping_cost": 9.0},
    ]
    stats = {"GINTRACOM": (6, 10), "SERVIENTREGA": (9, 10)}
    opts, note = score_carriers(quotes, stats, 25.0, 10.0, 1, None, s, "SIMULATED")
    assert len(opts) == 2
    assert any(o.is_best_profit and o.carrier_name == "GINTRACOM" for o in opts)
    assert any(o.is_best_probability and o.carrier_name == "SERVIENTREGA" for o in opts)
    assert note is not None


def test_order_draft_apply_and_undo():
    s = StoreSettings()
    draft = OrderDraft(sku="SKU-1", product_name="Prod A", dropi_product_id=100, unit_sale_price=20.0, unit_supplier_cost=10.0, shipping_cost=4.0, total_cod=20.0)
    orig = calculate_profitability(20.0, 10.0, 4.0, 0.2, "Base", s)
    order = IncomingOrder(
        id="ORD-TEST",
        customer_name="Ana Perez",
        phone="0991234567",
        city="Guayaquil",
        draft=draft,
        original_draft=draft.model_copy(deep=True),
        original_profitability=orig,
        current_profitability=orig.model_copy(deep=True),
    )

    apply_shield_result(order, "RETENER", 75.0, "Riesgo alto", "Hola", "SIMULATED", s)
    assert order.status == "EN_REVISION"
    assert len(order.changelog) == 1

    apply_supplier_substitute(order, 200, "Prod B", 6.0, None, 12.0, "Más barato", "SIMULATED", s)
    assert order.draft.dropi_product_id == 200
    assert "ID 100" in order.changelog[-1].message
    assert "ID 200" in order.changelog[-1].message

    apply_carrier_choice(order, 2, "SERVIENTREGA", 4.2, 0.85, "ALTA", "SIMULATED", s)
    assert order.draft.carrier_name == "SERVIENTREGA"

    undone = undo_last_change(order, s)
    assert undone is not None
    assert order.draft.carrier_name is None
    assert len(order.changelog) == 2


def test_toon_parser_real_snippets():
    carriers_raw = "items[2]{id,name}:\n  4,GINTRACOM\n  2,SERVIENTREGA\ncount: 2"
    rows = parse_toon_tabular(carriers_raw, "items")
    assert len(rows) == 2
    assert rows[0]["name"] == "GINTRACOM"

    prod_raw = (
        "items[1]:\n"
        "  - id: 6572\n"
        "    name: Stitch Funko 45cm\n"
        "    sale_price: 11\n"
        "    suggested_price: 20\n"
        "    stock: 100\n"
        "    categories[1]: Jugueteria\n"
        "    variations[0]:\n"
    )
    prods = parse_toon_products(prod_raw)
    assert len(prods) == 1
    assert prods[0]["id"] == 6572
    assert prods[0]["sale_price"] == 11
    assert prods[0]["categories"] == ["Jugueteria"]


def test_city_resolution_surfaces_mcp_failure(monkeypatch):
    gateway = McpDropiGateway()

    async def fail_call(tool_name, arguments, trace):
        raise RuntimeError(
            f"Dropi MCP unavailable for {tool_name} ({len(arguments)} args, {len(trace)} trace entries)"
        )

    monkeypatch.setattr(gateway, "_call_tool_text", fail_call)

    with pytest.raises(RuntimeError, match="Dropi MCP unavailable"):
        asyncio.run(gateway.resolve_city("Guayaquil"))
