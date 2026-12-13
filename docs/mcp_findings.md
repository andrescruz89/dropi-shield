# Sprint 0 — Hallazgos Reales del MCP de Dropi (`docs/mcp_findings.md`)

**Servidor:** `https://mcp.dropi.co/mcp`  
**País de la cuenta probada:** Ecuador (`country_id: 1`, moneda `USD`)  
**Herramientas disponibles (11):** `create_order`, `get_customer_fingerprint_profile`, `get_order`, `list_carriers`, `list_categories`, `list_departments`, `list_orders`, `list_products`, `list_statuses`, `quote_shipping`, `search_cities`.

---

## Hallazgo crítico transversal: Formato de respuesta (TOON)

Las herramientas de listado del MCP de Dropi **no devuelven JSON**, sino **TOON** (texto estructurado tabular / tipo YAML):
- Tablas compactas: `items[4]{id,name}:\n  4,GINTRACOM\n  1,LAARCOURIER...`
- Objetos anidados: `items[19]:\n  - id: 13384\n    name: "..."\n    sale_price: 13...`

**Decisión:** `integrations/dropi_mcp.py` debe incluir un **parser determinista de TOON** para convertir estas respuestas a diccionarios Python sin gastar tokens ni depender del LLM.

---

## Respuestas a la tabla de premisas (§3)

| # | Pregunta a validar | Respuesta real observada | Decisión / Plan implementado |
|---|---|---|---|
| 1 | ¿`list_products` devuelve precio proveedor, precio sugerido, stock y categoría? ¿Permite buscar por nombre y categoría? | **SÍ.** Devuelve `id`, `sku`, `name`, `sale_price`, `suggested_price`, `stock`, `supplier_id`, `categories[]`, `gallery[].urlS3`, `variations[]`. Soporta filtros `search` (texto literal en nombre), `category` (nombre exacto de `list_categories`), `min_price`/`max_price` (ambos requeridos juntos), `get_stock`, `start_data`, `page_size` (1–100). | Usar `list_products` directamente con `category` y `search` para buscar sustitutos. Si el producto tiene `variations` no vacío, usar el `stock` de la variación o marcarlo como `VARIABLE`. |
| 2 | ¿Qué campo de `list_products` es el **precio proveedor** y cómo se distingue del precio sugerido? | **`sale_price`** (y `simple_price`) es el **precio proveedor** (lo que paga la tienda a Dropi, ej. `11` USD en *Stitch Funko 45cm*). **`suggested_price`** es el precio de venta sugerido al público (ej. `20` USD). | Mapear `sale_price` → `dropi_supplier_price` (costo vigente en Dropi) y comparar contra `StoreProduct.supplier_cost` (costo configurado en `products.json`). |
| 3 | ¿`quote_shipping` devuelve varias transportadoras en una sola llamada o hay que iterar `list_carriers`? | **Una sola llamada** cotiza **todas las transportadoras habilitadas** y devuelve `carrier`, `shipping_cost`, `service`, `insurance`, `trajectory` (o `shipping_cost: null` + `error`). | No iterar `list_carriers` para cotizar. Usar `list_carriers` solo para mapear nombre de transportadora → `distribution_company_id` al crear la orden. |
| 4 | ¿`list_orders` expone transportadora, ciudad destino y estado final? | **SÍ.** Devuelve `order_id`, `status`, `customer_name`, `customer_phone`, `city`, `total`, `currency`, `payment_method`, `shipping_company`, `rate_type`, `created_at`, `tracking_code`. Ventana máxima de consulta: 90 días (`from`/`until` `YYYY-MM-DD`). | Usar `list_orders` (ventana reciente de 90 días) para calcular `p_c` suavizado por `shipping_company` y `city`. Si `total_c` es menor al mínimo de muestras configurable, aplicar el previo declarado y marcar confianza baja. |
| 5 | ¿Qué devuelve `get_customer_fingerprint_profile`? | Devuelve `buyer_type`, `risk_label`, `delivery_probability` y `return_probability` (sobre el total de órdenes incluyendo en tránsito, no suman 100), o el texto `"No se encontró huella digital para ese teléfono."` si no hay registro. | Tratar `"No se encontró huella digital..."` y `0/0` como "sin datos suficientes" (nunca como comprador riesgoso). Mostrar `buyer_type` y `risk_label` tal cual. |
| 6 | ¿`create_order` acepta producto, transportadora, ciudad y valor COD? ¿Hay sandbox? | **SÍ.** Acepta `name`, `surname`, `dir`, `state`, `city`, `phone`, `rate_type` (`"CON RECAUDO"` / `"SIN RECAUDO"`), `distribution_company_id` (opcional), `products: [{id, price, quantity, variation_id?}]`. **No tiene modo sandbox**: cada llamada crea una orden real. | Mantener `DRY_RUN=true` por defecto y exigir confirmación humana explícita antes de invocar `create_order`. |
| 7 | ¿Con qué datos se resuelve la ciudad destino? | `search_cities(name)` devuelve `id`, `department_id`, `name`, `cod_dane`, `zip_code` (ej. Guayaquil → `id: 732, department_id: 44, cod_dane: "201001002001", zip_code: "1"`). `list_departments()` devuelve `id`, `name`, `department_code`. | Resolver `destination_city` en vivo con `search_cities` y caché en memoria; si Dropi falla o no encuentra la ciudad, no cotizar con datos locales inventados. |
| 8 | ¿El token OAuth del MCP caduca? | El refresh token en `dropi_tokens.json` se renueva automáticamente (`POST /oauth/token` 200 OK); si expira o se revoca, `OAuthClientProvider` abre el flujo OAuth en navegador (`localhost:8765/callback`). | Mantener `FileTokenStorage` y `auth_mcp.py` con estado visible en la UI para reautenticación guiada. |

---

## Catálogo real de muestra extraído de `list_products` (Ecuador, USD)

Productos reales útiles para poblar `data/products.json` (incluyendo categorías con sustitutos reales):
- **Juguetería:** `6572` — *Stitch Funko 45cm* (`sale_price: 11`, `suggested_price: 20`, `stock: 100`)
- **Belleza:**
  - `123381` — *depilador 2 en 1 portatil doble cabeza* (`sale_price: 5.46`, `suggested_price: 5.47`, `stock: 68`)
  - `121240` — *Depiladora Femenina 4 N 1* (`sale_price: 7.45`, `suggested_price: 12.99`, `stock: 121`)
  - `132185` — *TRATAMIENTO COLAGENO FORTALECER PESTAÑAS* (`sale_price: 2.25`, `suggested_price: 15`, `stock: 44`)
- **Tecnología:**
  - `152331` — *LAMPARA LED FLEXIBLE USB* (`sale_price: 4.23`, `suggested_price: 19`, `stock: 534`)
  - `155279` — *AUDÍFONOS INALÁMBRICOS SONY SN-09* (`sale_price: 14`, `suggested_price: 25`, `stock: 123`)
  - `126884` — *Parlante Bluetooth con Luces LED* (`sale_price: 21.18`, `suggested_price: 21.18`, `stock: 100`)
- **Hogar:**
  - `13153` — *TRAPEADORA ROBOT K556 GRANDE* (`sale_price: 18`, `suggested_price: 30`, `stock: 85`)
  - `103126` — *Lámpara de emergencia sander* (`sale_price: 17`, `suggested_price: 25`, `stock: 360`)
  - `103669` — *Fuente de agua para perros al aire libre* (`sale_price: 11`, `suggested_price: 30`, `stock: 97`)
- **Moda:** `107191` — *CASIO GSHOCK NEGRO MATE* (`sale_price: 9.99`, `suggested_price: 24`, `stock: 199`)
