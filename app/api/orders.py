"""Rutas de órdenes, análisis inteligente, aplicación de cambios y creación en Dropi."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.serializers import serialize_order_masked
from app.config import DRY_RUN
from app.integrations.llm.factory import create_llm_client
from app.services.carrier_service import evaluate_carriers_for_order
from app.services.order_service import (
    apply_proposal_to_order,
    build_dropi_create_payload,
    create_incoming_order,
    create_order_in_dropi,
    create_preset_order,
    get_order,
    list_orders,
    load_settings,
    undo_order,
)
from app.services.price_watch_service import check_supplier_price
from app.services.shield_service import evaluate_order_shield
from app.services.stores import get_gateway
from app.services.substitute_service import find_substitute_candidates

router = APIRouter(prefix="/api/orders", tags=["orders"])


class CreateOrderInput(BaseModel):
    preset: str | None = None  # normal, price_increased, high_risk, carrier_tradeoff, low_margin, random
    customer_name: str | None = None
    phone: str | None = None
    city: str | None = None
    address: str = "Av. Principal y Calle 10"
    state: str = ""
    sku: str | None = None
    quantity: int = Field(default=1, ge=1)


class AnalyzeRequest(BaseModel):
    source: str = "REAL_MCP"
    provider: str | None = None
    api_key: str | None = None
    model: str | None = None


class ApplyRequest(BaseModel):
    action: str  # shield, substitute, accept_new_cost, update_sale_price, carrier
    payload: dict


class SubmitDropiRequest(BaseModel):
    source: str = "REAL_MCP"
    dry_run: bool = DRY_RUN
    human_confirmed: bool = False
    ignore_shield_warning: bool = False
    idempotency_key: str | None = None


@router.get("")
def api_list_orders():
    return {"orders": [serialize_order_masked(o) for o in list_orders()]}


@router.post("")
def api_create_order(req: CreateOrderInput):
    try:
        if req.preset:
            order = create_preset_order(req.preset)
        else:
            if not all(
                value and value.strip()
                for value in (req.customer_name, req.phone, req.state, req.city, req.sku)
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Indica preset o completa customer_name, phone, state (provincia), city y sku.",
                )
            order = create_incoming_order(
                customer_name=req.customer_name,
                phone=req.phone,
                city=req.city,
                address=req.address,
                state=req.state,
                sku=req.sku,
                quantity=req.quantity,
            )
        return {"order": serialize_order_masked(order)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{order_id}")
def api_get_order(order_id: str):
    order = get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada.")
    data = serialize_order_masked(order)
    data["create_payload_preview"] = build_dropi_create_payload(order)
    return {"order": data}


@router.post("/{order_id}/shield")
async def api_shield(order_id: str, req: AnalyzeRequest):
    order = get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada.")
    settings = load_settings()
    gateway = get_gateway(req.source)
    llm, _, _ = create_llm_client(req.provider or settings.ai_provider, req.api_key, req.model or settings.ai_model)
    try:
        proposal = await evaluate_order_shield(order, gateway, settings, llm)
        return {"proposal": proposal.model_dump(mode="json")}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Error ejecutando Escudo ({gateway.source}): {exc}")


@router.post("/{order_id}/supplier-check")
async def api_supplier_check(order_id: str, req: AnalyzeRequest):
    order = get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada.")
    settings = load_settings()
    gateway = get_gateway(req.source)
    llm, _, _ = create_llm_client(req.provider or settings.ai_provider, req.api_key, req.model or settings.ai_model)
    try:
        price_check, live_prod, trace1 = await check_supplier_price(order, gateway, settings)
        substitutes = []
        trace2 = []
        if price_check.needs_substitutes:
            substitutes, trace2 = await find_substitute_candidates(
                order, price_check, live_prod, gateway, settings, llm
            )
        return {
            "price_check": price_check.model_dump(mode="json"),
            "substitutes": [s.model_dump(mode="json") for s in substitutes],
            "similarity_warning": "Similar no significa idéntico: verifica calidad y reputación del proveedor.",
            "source": gateway.source,
            "mcp_trace": trace1 + trace2,
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Error revisando proveedor ({gateway.source}): {exc}")


@router.post("/{order_id}/carriers")
async def api_carriers(order_id: str, req: AnalyzeRequest):
    order = get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada.")
    settings = load_settings()
    gateway = get_gateway(req.source)
    try:
        options, tradeoff_note, trace = await evaluate_carriers_for_order(order, gateway, settings)
        return {
            "carriers": [o.model_dump(mode="json") for o in options],
            "tradeoff_note": tradeoff_note,
            "source": gateway.source,
            "mcp_trace": trace,
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Error cotizando transportadoras ({gateway.source}): {exc}")


@router.post("/{order_id}/apply")
def api_apply(order_id: str, req: ApplyRequest):
    try:
        updated = apply_proposal_to_order(order_id, req.action, req.payload)
        return {"order": serialize_order_masked(updated)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{order_id}/undo")
def api_undo(order_id: str):
    try:
        updated = undo_order(order_id)
        return {"order": serialize_order_masked(updated)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{order_id}/create")
async def api_create_in_dropi(order_id: str, req: SubmitDropiRequest):
    effective_dry_run = True if DRY_RUN and req.dry_run else req.dry_run
    gateway = get_gateway(req.source)
    try:
        order, result, trace = await create_order_in_dropi(
            order_id=order_id,
            gateway=gateway,
            dry_run=effective_dry_run,
            human_confirmed=req.human_confirmed,
            ignore_shield_warning=req.ignore_shield_warning,
            idempotency_key=req.idempotency_key,
        )
        return {
            "order": serialize_order_masked(order),
            "dropi_result": result,
            "source": gateway.source,
            "mcp_trace": trace,
        }
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Error creando orden en Dropi: {exc}")
