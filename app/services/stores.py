"""Instancias compartidas de almacenamiento JSON y fábrica de DropiGateway."""

from app.config import DATA_DIR
from app.infra.demo_seed import (
    default_orders_dict,
    default_products_dict,
    default_settings_dict,
)
from app.infra.json_store import JsonStore
from app.integrations.dropi_gateway import DropiGateway
from app.integrations.dropi_mcp import McpDropiGateway
from app.integrations.dropi_simulated import SimulatedDropiGateway

products_store = JsonStore(DATA_DIR / "products.json", default_products_dict)
orders_store = JsonStore(DATA_DIR / "orders.json", default_orders_dict)
settings_store = JsonStore(DATA_DIR / "settings.json", default_settings_dict)

_mcp_gateway = McpDropiGateway()
_sim_gateway = SimulatedDropiGateway()


def ensure_data_files() -> None:
    products_store.ensure_exists()
    orders_store.ensure_exists()
    settings_store.ensure_exists()


def reset_demo_data() -> None:
    """Restablece los JSON de demo al estado inicial (RF-9.2)."""
    products_store.write(default_products_dict())
    orders_store.write(default_orders_dict())
    settings_store.write(default_settings_dict())


def get_gateway(source: str = "REAL_MCP") -> DropiGateway:
    if (source or "").upper().strip() == "SIMULATED":
        return _sim_gateway
    return _mcp_gateway
