"""Entidades de dominio (Pydantic) sin dependencias de I/O ni frameworks web."""

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


DataSource = Literal["REAL_MCP", "SIMULATED"]
ProductStatus = Literal["ACTIVE", "PRICE_CHANGED", "OUT_OF_STOCK"]
OrderStatus = Literal["RECIBIDA", "EN_REVISION", "LISTA", "CREADA"]
ShieldDecision = Literal["APROBAR", "RETENER"]


class DropiIdHistoryEntry(BaseModel):
    id: int
    costo: float
    desde: str
    hasta: str | None = None
    motivo: str


class StoreProduct(BaseModel):
    sku: str
    name: str
    image_url: str = ""
    sale_price: float = Field(..., gt=0)
    dropi_product_id: int
    variation_id: int | None = None
    supplier_cost: float = Field(..., ge=0)
    dropi_live_price: float | None = None
    dropi_live_stock: int | None = None
    last_checked_at: str | None = None
    category: str = ""
    status: ProductStatus = "ACTIVE"
    dropi_id_history: list[DropiIdHistoryEntry] = Field(default_factory=list)


class StoreSettings(BaseModel):
    schema_version: int = 1
    ai_provider: str = "gemini"
    ai_model: str = ""
    base_return_rate: float = Field(default=0.20, ge=0.0, le=0.95)
    return_freight_factor: float = Field(default=1.0, ge=0.0, le=3.0)
    platform_fee: float = Field(default=0.0, ge=0.0)
    cpa_target: float = Field(default=2.0, ge=0.0)
    min_profit_usd: float = Field(default=2.0, ge=0.0)
    similarity_threshold: float = Field(default=0.55, ge=0.0, le=1.0)
    min_carrier_samples: int = Field(default=5, ge=1)
    carrier_prior_rate: float = Field(default=0.80, gt=0.0, lt=1.0)
    carrier_prior_weight: float = Field(default=10.0, gt=0.0)
    default_shipping_cost: float = Field(default=4.50, ge=0.0)


class ProfitabilityAssumptions(BaseModel):
    base_return_rate: float
    effective_return_rate: float
    return_rate_source: str
    return_freight_factor: float
    platform_fee: float
    cpa_target: float


class ProfitabilityResult(BaseModel):
    calculable: bool = True
    reason: str | None = None
    sale_price: float | None = None
    supplier_cost: float | None = None
    shipping_cost: float | None = None
    platform_fee: float | None = None
    effective_return_rate: float | None = None
    utility_if_delivered: float | None = None
    loss_if_returned: float | None = None
    expected_profit_before_ads: float | None = None
    expected_profit: float | None = None
    margin_pct: float | None = None
    max_cpa: float | None = None
    max_tolerable_return_rate: float | None = None
    min_sale_price_for_target: float | None = None
    assumptions: ProfitabilityAssumptions | None = None


class ChangeLogEntry(BaseModel):
    entry_id: str
    change_type: Literal["SHIELD", "SUPPLIER_SUBSTITUTE", "SUPPLIER_COST_SYNC", "SALE_PRICE", "CARRIER"]
    before_summary: str
    after_summary: str
    message: str
    reason: str
    source: DataSource
    timestamp: str = Field(default_factory=utc_now_iso)
    previous_snapshot: dict[str, Any] | None = None


class OrderDraft(BaseModel):
    sku: str
    product_name: str
    dropi_product_id: int
    variation_id: int | None = None
    quantity: int = Field(default=1, ge=1)
    unit_sale_price: float = Field(..., gt=0)
    unit_supplier_cost: float = Field(..., ge=0)
    shipping_cost: float | None = None
    carrier_id: int | None = None
    carrier_name: str | None = None
    carrier_delivery_prob: float | None = None
    carrier_confidence: str | None = None
    shield_decision: ShieldDecision | None = None
    shield_risk_score: float | None = None
    shield_reason: str | None = None
    shield_whatsapp: str | None = None
    effective_return_rate: float = 0.20
    return_rate_source: str = "Tasa base configurada"
    total_cod: float = 0.0


class IncomingOrder(BaseModel):
    id: str
    created_at: str = Field(default_factory=utc_now_iso)
    status: OrderStatus = "RECIBIDA"
    scenario_tag: str | None = None
    customer_name: str
    phone: str
    address: str = "Av. Principal y Calle 10"
    city: str
    state: str = ""
    draft: OrderDraft
    original_draft: OrderDraft
    original_profitability: ProfitabilityResult
    current_profitability: ProfitabilityResult
    changelog: list[ChangeLogEntry] = Field(default_factory=list)
    dropi_order_id: str | None = None
    dropi_order_status: str | None = None
    dry_run_created: bool = True
    idempotency_key: str | None = None


class ShieldProposal(BaseModel):
    decision: ShieldDecision
    risk_score: float = Field(..., ge=0.0, le=100.0)
    verdict_source: Literal["IA", "REGLAS"] = "REGLAS"
    history_found: bool = False
    buyer_type: str = ""
    risk_label: str = ""
    delivery_probability: float | None = None
    return_probability: float | None = None
    recommended_return_rate: float
    return_rate_explanation: str
    reason: str
    whatsapp_message: str
    source: DataSource
    mcp_trace: list[str] = Field(default_factory=list)


class PriceCheckResult(BaseModel):
    sku: str
    dropi_product_id: int
    product_name: str
    configured_cost: float
    live_price: float | None
    live_stock: int | None = None
    diff_usd: float | None = None
    diff_pct: float | None = None
    status: Literal["UNCHANGED", "INCREASED", "DECREASED", "OUT_OF_STOCK", "LOW_MARGIN", "UNAVAILABLE"]
    needs_substitutes: bool = False
    reason: str
    min_sale_price_needed: float | None = None
    source: DataSource


class SubstituteCandidate(BaseModel):
    dropi_product_id: int
    variation_id: int | None = None
    name: str
    category: str = ""
    image_url: str = ""
    supplier_price: float
    suggested_price: float | None = None
    stock: int = 0
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    similarity_reason: str = ""
    savings_vs_live_usd: float
    expected_profit: float | None = None
    margin_pct: float | None = None
    recommended: bool = False


class CarrierOption(BaseModel):
    carrier_id: int | None = None
    carrier_name: str
    shipping_cost: float | None = None
    service: str = ""
    available: bool = True
    unavailable_reason: str | None = None
    delivered_count: int = 0
    total_samples: int = 0
    delivery_probability: float
    confidence: Literal["ALTA", "MEDIA", "BAJA"]
    confidence_detail: str
    expected_profit: float | None = None
    margin_pct: float | None = None
    is_best_profit: bool = False
    is_best_probability: bool = False
    source: DataSource
