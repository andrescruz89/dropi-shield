"""Serializadores seguros para respuestas HTTP (Regla #2: anonimización obligatoria)."""

from app.domain.models import IncomingOrder
from app.infra.masking import mask_address, mask_name, mask_sensitive_data


def serialize_order_masked(order: IncomingOrder) -> dict:
    """Devuelve el diccionario de la orden con datos personales enmascarados."""
    data = order.model_dump(mode="json")
    data["masked_customer"] = mask_name(order.customer_name)
    data["masked_phone"] = mask_sensitive_data(order.phone)
    data["masked_address"] = mask_address(order.address)
    # No exponer datos crudos en la respuesta de UI
    data["customer_name"] = data["masked_customer"]
    data["phone"] = data["masked_phone"]
    data["address"] = data["masked_address"]
    return data
