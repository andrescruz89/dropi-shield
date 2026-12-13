"""Contratos de integración con Dropi y plataformas de tienda (§6.1, §6.4)."""

from abc import ABC, abstractmethod
from typing import Any

from app.domain.models import DataSource


class DropiGateway(ABC):
    """Interfaz desacoplada para consultar y crear órdenes en Dropi (MCP real o simulado)."""

    source: DataSource

    @abstractmethod
    async def list_tools(self) -> list[str]:
        """Lista herramientas disponibles (o capacidades simuladas)."""

    @abstractmethod
    async def list_products(
        self,
        search: str = "",
        category: str | None = None,
        page_size: int = 30,
        start_data: int = 0,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Retorna lista normalizada de productos Dropi y traza MCP."""

    @abstractmethod
    async def get_product_by_id(self, dropi_product_id: int, search_hint: str = "") -> tuple[dict[str, Any] | None, list[str]]:
        """Obtiene un producto Dropi por su ID."""

    @abstractmethod
    async def list_carriers(self) -> tuple[list[dict[str, Any]], list[str]]:
        """Lista transportadoras habilitadas (`id`, `name`)."""

    @abstractmethod
    async def resolve_city(self, city_name: str) -> tuple[dict[str, Any] | None, list[str]]:
        """Resuelve ciudad destino (`id`, `department_id`, `name`, `cod_dane`, `zip_code`)."""

    @abstractmethod
    async def quote_shipping(
        self,
        city_name: str,
        dropi_product_id: int,
        quantity: int,
        unit_price: float,
        variation_id: int | None = None,
        cash_on_delivery: bool = True,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Cotiza flete en todas las transportadoras disponibles."""

    @abstractmethod
    async def list_orders(self, result_number: int = 50) -> tuple[list[dict[str, Any]], list[str]]:
        """Lista órdenes recientes de la cuenta Dropi."""

    @abstractmethod
    async def get_customer_fingerprint(self, phone: str) -> tuple[dict[str, Any], list[str]]:
        """Consulta huella digital del comprador por teléfono."""

    @abstractmethod
    async def create_order(self, payload: dict[str, Any], dry_run: bool = True) -> tuple[dict[str, Any], list[str]]:
        """Crea orden en Dropi respetando la compuerta DRY_RUN."""


class StorePlatformAdapter(ABC):
    """Contrato preparado para conectar Shopify / WooCommerce / webhooks en el futuro (§6.4)."""

    @abstractmethod
    async def receive_incoming_order(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        """Normaliza una orden entrante desde la plataforma de la tienda."""

    @abstractmethod
    async def sync_product_mapping(self, sku: str, new_dropi_product_id: int, new_cost: float) -> None:
        """Sincroniza el mapeo SKU -> ID Dropi en la tienda externa."""

    @abstractmethod
    async def mark_order_fulfilled(self, external_order_id: str, dropi_order_id: str) -> None:
        """Marca la orden en la tienda con el ID creado en Dropi."""
