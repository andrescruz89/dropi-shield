# Dropi Store Copilot

Copiloto para **administradores de tiendas dropshipping** que venden productos de Dropi (COD Ecuador). Antes de crear cada orden en Dropi, protege el margen y la tasa de entrega respondiendo tres preguntas:

1. **🛡️ Escudo Anti-Devolución:** consulta la huella digital del comprador (`get_customer_fingerprint_profile`) y ajusta la tasa de devolución esperada.
2. **🏷️ Vigilancia de Proveedor y Sustitutos:** compara el costo configurado en tu catálogo contra el precio vigente en Dropi (`list_products`); si subió o no hay stock, propone hasta 3 sustitutos reales con similitud IA y rentabilidad determinista.
3. **🚚 Recomendador de Transportadora:** cotiza fletes (`quote_shipping`) y cruza probabilidad de entrega suavizada desde tu historial (`list_orders`) para recomendar la opción de mayor ganancia esperada o mayor probabilidad de entrega.

Cada decisión queda registrada en una **bitácora textual** y recalcula la **rentabilidad antes vs. después**.

---

## Instalación y arranque

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload
```

Abre `http://localhost:8000` en tu navegador.

## Variables de entorno (`.env.example`)

- `DRY_RUN=true` (por defecto): bloquea cualquier escritura real en `create_order` de Dropi.
- `DEMO_ENABLED=true`: habilita `/api/demo/reset` y datos iniciales de demostración.
- `GEMINI_API_KEY` / `ANTHROPIC_API_KEY`: opcionales (también pueden ingresarse en memoria desde la UI). Si no se configuran, el sistema usa respaldo determinista sin fallar.

## Datos reales vs. simulados

- **Modo `REAL_MCP`:** consulta en vivo `https://mcp.dropi.co/mcp` vía OAuth (`dropi_tokens.json`). Los hallazgos verificados del MCP están en `docs/mcp_findings.md`.
- **Modo `SIMULATED`:** respaldo sin conexión claramente rotulado `SIMULADO` en la UI y bitácora.
- **Datos sembrados de demo:** en `data/products.json`, `SKU-DEP-01` (*Depiladora Femenina 4 N 1*) y `SKU-LAM-02` (*Lámpara de emergencia sander*) tienen su `supplier_cost` inicial sembrado por debajo del precio real de Dropi para demostrar la detección de aumento de costo y sustitución real.

## Preparación para plugin de tienda (§6.4)

`app/integrations/dropi_gateway.py` define:
- `DropiGateway`: desacopla Dropi MCP del dominio.
- `StorePlatformAdapter`: contrato preparado para conectar webhooks/productos de Shopify o WooCommerce en producción (desactivando `DEMO_ENABLED`).

## Pruebas

```powershell
pytest -v
```
