import { esc, money, sourceBadge } from "./api.js";

export function renderOrderPanel(order) {
  const emptyEl = document.getElementById("orderPanelEmpty");
  const panelEl = document.getElementById("orderPanelContent");
  if (!order) {
    emptyEl.classList.remove("hidden");
    panelEl.classList.add("hidden");
    return;
  }
  emptyEl.classList.add("hidden");
  panelEl.classList.remove("hidden");

  const d = order.draft;
  const locked = order.status === "CREADA";

  document.getElementById("panelOrderHeader").innerHTML = `
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <div class="flex items-center gap-2">
          <span class="font-mono text-base font-bold text-white">${esc(order.id)}</span>
          <span class="text-xs px-2.5 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-slate-200 font-semibold">${esc(order.status)}</span>
          ${order.dropi_order_id ? `<span class="text-xs px-2.5 py-0.5 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-semibold">Dropi ID: ${esc(order.dropi_order_id)} (${esc(order.dropi_order_status)})</span>` : ""}
        </div>
        <p class="text-xs text-slate-400 mt-0.5">${esc(order.scenario_tag || "Orden entrante de tienda")}</p>
      </div>
      <div class="flex items-center gap-2">
        <button onclick="window.appActions.undoLastChange()" ${locked || !(order.changelog || []).length ? "disabled" : ""}
          class="text-xs px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 border border-slate-700 text-slate-200 transition">
          ↩ Deshacer último cambio
        </button>
        <button onclick="window.appActions.openCreateModal()" ${locked ? "disabled" : ""}
          class="text-xs px-4 py-1.5 rounded-lg bg-orange-600 hover:bg-orange-500 disabled:opacity-40 text-white font-semibold transition">
          🚀 Crear orden en Dropi
        </button>
      </div>
    </div>`;

  // Columna izquierda: datos enmascarados de la orden
  document.getElementById("panelOrderMeta").innerHTML = `
    <h3 class="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">Datos de la Orden (Anonimizados)</h3>
    <dl class="space-y-2 text-xs">
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Cliente:</dt><dd class="text-white font-medium">${esc(order.masked_customer)}</dd></div>
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Teléfono:</dt><dd class="text-white font-mono">${esc(order.masked_phone)}</dd></div>
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Provincia:</dt><dd class="text-white">${esc(order.state || "—")}</dd></div>
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Ciudad:</dt><dd class="text-white">${esc(order.city)}</dd></div>
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Dirección:</dt><dd class="text-slate-300">${esc(order.masked_address)}</dd></div>
      <hr class="border-slate-800 my-2" />
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Producto:</dt><dd class="text-white font-medium text-right">${esc(d.product_name)}</dd></div>
      <div class="flex justify-between gap-2"><dt class="text-slate-400">ID Dropi activo:</dt><dd class="text-indigo-300 font-mono font-bold">#${esc(d.dropi_product_id)}</dd></div>
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Cantidad:</dt><dd class="text-white">${esc(d.quantity)}</dd></div>
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Total COD:</dt><dd class="text-emerald-300 font-bold">${money(d.total_cod)}</dd></div>
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Transportadora:</dt><dd class="text-white">${esc(d.carrier_name || "Sin asignar")}</dd></div>
      <div class="flex justify-between gap-2"><dt class="text-slate-400">Escudo:</dt><dd class="text-white">${d.shield_decision ? `${esc(d.shield_decision)} (${Math.round(d.shield_risk_score)}/100)` : "Pendiente"}</dd></div>
    </dl>`;

  // Columna derecha: Rentabilidad antes vs después
  const orig = order.original_profitability || {};
  const curr = order.current_profitability || {};
  const delta = (curr.expected_profit ?? 0) - (orig.expected_profit ?? 0);
  const deltaCls = delta > 0.009 ? "text-emerald-300" : delta < -0.009 ? "text-rose-300" : "text-slate-300";
  const deltaSign = delta > 0 ? "+" : "";

  document.getElementById("panelProfitability").innerHTML = `
    <div class="flex items-center justify-between mb-3">
      <h3 class="text-xs font-semibold uppercase tracking-wider text-slate-400">Rentabilidad Antes vs. Después</h3>
      <span class="text-xs font-bold ${deltaCls}">Δ ${deltaSign}${money(delta)}</span>
    </div>
    <div class="grid grid-cols-2 gap-2 mb-3">
      <div class="p-2.5 rounded-lg bg-slate-950 border border-slate-800">
        <div class="text-[10px] text-slate-400">Original al llegar</div>
        <div class="text-base font-bold text-slate-200">${money(orig.expected_profit)}</div>
        <div class="text-[10px] text-slate-500">Margen ${orig.margin_pct ?? "—"}%</div>
      </div>
      <div class="p-2.5 rounded-lg bg-slate-950 border ${(curr.expected_profit ?? 0) >= 0 ? "border-emerald-500/40" : "border-rose-500/40"}">
        <div class="text-[10px] text-slate-400">Actual (con cambios)</div>
        <div class="text-base font-bold ${(curr.expected_profit ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"}">${money(curr.expected_profit)}</div>
        <div class="text-[10px] text-slate-400">Margen ${curr.margin_pct ?? "—"}%</div>
      </div>
    </div>
    <dl class="space-y-1.5 text-xs">
      <div class="flex justify-between"><dt class="text-slate-400">Precio venta COD:</dt><dd class="text-white">${money(curr.sale_price)}</dd></div>
      <div class="flex justify-between"><dt class="text-slate-400">Costo proveedor:</dt><dd class="text-white">${money(curr.supplier_cost)}</dd></div>
      <div class="flex justify-between"><dt class="text-slate-400">Flete:</dt><dd class="text-white">${money(curr.shipping_cost)}</dd></div>
      <div class="flex justify-between"><dt class="text-slate-400">Tasa devolución usada:</dt><dd class="text-amber-300 font-semibold">${curr.effective_return_rate != null ? `${(curr.effective_return_rate * 100).toFixed(0)}%` : "—"}</dd></div>
      <div class="flex justify-between"><dt class="text-slate-400">CPA máx. equilibrio:</dt><dd class="text-slate-200">${money(curr.max_cpa)}</dd></div>
    </dl>
    <p class="mt-2 text-[10px] text-slate-400 bg-slate-950/80 border border-slate-800 rounded p-2">
      Origen tasa: ${esc(d.return_rate_source)} · Supuestos: flete regreso ${curr.assumptions?.return_freight_factor ?? 1}x, CPA obj. ${money(curr.assumptions?.cpa_target)}
    </p>`;

  // Bitácora de cambios
  const logs = order.changelog || [];
  document.getElementById("panelChangelog").innerHTML = `
    <h3 class="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">Bitácora de Cambios (${logs.length})</h3>
    ${
      !logs.length
        ? `<p class="text-xs text-slate-500">Aún no hay cambios aplicados. Ejecuta Escudo, Revisar proveedor o Elegir transportadora.</p>`
        : `<ol class="space-y-2.5 border-l border-slate-700 pl-3">
            ${logs
              .map(
                (entry) => `
              <li class="text-xs">
                <div class="flex items-center gap-2 mb-0.5">
                  <span class="font-semibold text-indigo-300">${esc(entry.change_type)}</span>
                  ${sourceBadge(entry.source)}
                </div>
                <p class="text-slate-200 leading-relaxed">${esc(entry.message)}</p>
              </li>`
              )
              .join("")}
          </ol>`
    }`;
}

export function renderShieldProposal(proposal) {
  const box = document.getElementById("actionProposalBox");
  const delivery = proposal.delivery_probability == null ? "Sin dato" : `${proposal.delivery_probability}%`;
  const returns = proposal.return_probability == null ? "Sin dato" : `${proposal.return_probability}%`;
  const badge =
    proposal.decision === "APROBAR"
      ? `<span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40">APROBAR</span>`
      : `<span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-rose-500/20 text-rose-300 border border-rose-500/40">RETENER</span>`;

  box.innerHTML = `
    <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-2">
          <span class="text-sm font-bold text-white">🛡️ Resultado del Escudo</span>
          <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold ${proposal.verdict_source === "IA" ? "bg-indigo-500/20 text-indigo-300 border border-indigo-500/40" : "bg-slate-800 text-slate-300 border border-slate-700"}">
            ${proposal.verdict_source === "IA" ? "VEREDICTO IA" : "RESPALDO POR REGLAS"}
          </span>
          ${badge}
          ${sourceBadge(proposal.source)}
        </div>
        <span class="text-sm font-bold text-slate-200">Riesgo evaluado: ${Math.round(proposal.risk_score)}/100</span>
      </div>
      <div class="p-3 rounded-lg bg-indigo-950/30 border border-indigo-900/50">
        <div class="text-[10px] uppercase tracking-wider text-indigo-300 mb-1">Análisis y veredicto</div>
        <div class="text-sm text-slate-200 leading-relaxed">${esc(proposal.reason)}</div>
      </div>
      <div class="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1">
        <div class="text-[10px] uppercase tracking-wider text-slate-400">Señales recibidas de Dropi</div>
        <div class="text-xs text-slate-300">
          ${proposal.history_found ? "Historial disponible" : "Sin historial"} ·
          Perfil: <b>${esc(proposal.buyer_type)}</b> · ${esc(proposal.risk_label)}
        </div>
        <div class="text-xs text-slate-300">Entregas: <b>${esc(delivery)}</b> · Devoluciones: <b>${esc(returns)}</b></div>
        <div class="text-[10px] text-slate-500">Tasa usada para rentabilidad: ${esc(proposal.return_rate_explanation)}</div>
      </div>
      <div class="p-2.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-emerald-200">
        <div class="text-[10px] text-slate-400 mb-1">Mensaje WhatsApp sugerido:</div>
        ${esc(proposal.whatsapp_message)}
      </div>
      <div class="flex justify-end">
        <button onclick="window.appActions.applyShield()" class="text-xs px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold">
          ✅ Aplicar al borrador
        </button>
      </div>
    </div>`;
}

export function renderSupplierProposal(data) {
  const box = document.getElementById("actionProposalBox");
  const pc = data.price_check;
  const subs = data.substitutes || [];

  const subsHtml = subs.length
    ? `<div class="space-y-2 mt-3">
        <div class="text-[11px] text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-1.5">
          ⚠️ ${esc(data.similarity_warning)}
        </div>
        ${subs
          .map(
            (s, idx) => `
          <div class="p-3 rounded-lg bg-slate-900 border ${s.recommended ? "border-emerald-500/50" : "border-slate-800"} flex flex-wrap items-center justify-between gap-3">
            <div class="space-y-0.5 max-w-md">
              <div class="flex items-center gap-2">
                <span class="text-xs font-bold text-white">${esc(s.name)}</span>
                <span class="text-[10px] font-mono text-indigo-300">#${esc(s.dropi_product_id)}</span>
                ${s.recommended ? `<span class="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 font-semibold">Recomendado</span>` : ""}
              </div>
              <div class="text-[11px] text-slate-400">
                Similitud ${(s.similarity_score * 100).toFixed(0)}% · Stock ${esc(s.stock)} · ${esc(s.similarity_reason)}
              </div>
              <div class="text-xs text-slate-200">
                Costo: <b>${money(s.supplier_price)}</b> (ahorro ${money(s.savings_vs_live_usd)}) · Utilidad est.: <b class="text-emerald-300">${money(s.expected_profit)}</b>
              </div>
            </div>
            <button onclick="window.appActions.applySubstitute(${idx})"
              class="text-xs px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold">
              Aceptar sustituto
            </button>
          </div>`
          )
          .join("")}
      </div>`
    : `<p class="text-xs text-slate-400 mt-2">No se encontraron productos con título y uso suficientemente similares, menor costo y stock disponible en Dropi.</p>`;

  box.innerHTML = `
    <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
      <div class="flex items-center justify-between">
        <span class="text-sm font-bold text-white">🏷️ Revisión de Proveedor</span>
        ${sourceBadge(data.source)}
      </div>
      <p class="text-xs text-slate-200">${esc(pc.reason)}</p>
      <div class="flex flex-wrap gap-2 pt-1">
        ${
          pc.live_price !== null && pc.status !== "OUT_OF_STOCK" && pc.status !== "UNAVAILABLE"
            ? `<button onclick="window.appActions.acceptNewCost(${Number(pc.live_price)})"
                class="text-xs px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200">
                Mantener producto y aceptar costo ${money(pc.live_price)}
              </button>`
            : ""
        }
        ${
          pc.min_sale_price_needed
            ? `<button onclick="window.appActions.updateSalePrice(${Number(pc.min_sale_price_needed)})"
                class="text-xs px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-amber-300">
                Subir mi precio de venta a ${money(pc.min_sale_price_needed)}
              </button>`
            : ""
        }
      </div>
      ${subsHtml}
    </div>`;
}

export function renderCarriersProposal(data) {
  const box = document.getElementById("actionProposalBox");
  const carriers = data.carriers || [];
  box.innerHTML = `
    <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
      <div class="flex items-center justify-between">
        <span class="text-sm font-bold text-white">🚚 Comparativa de Transportadoras</span>
        ${sourceBadge(data.source)}
      </div>
      ${data.tradeoff_note ? `<div class="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">⚖️ ${esc(data.tradeoff_note)}</div>` : ""}
      <div class="space-y-2">
        ${carriers
          .map(
            (c, idx) => `
          <div class="p-3 rounded-lg bg-slate-900 border ${c.is_best_profit ? "border-emerald-500/40" : "border-slate-800"} flex flex-wrap items-center justify-between gap-2">
            <div>
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="text-xs font-bold text-white">${esc(c.carrier_name)}</span>
                ${c.is_best_profit ? `<span class="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 font-semibold">🏆 Mayor ganancia esperada</span>` : ""}
                ${c.is_best_probability ? `<span class="text-[10px] px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-300 font-semibold">🎯 Mayor prob. de éxito</span>` : ""}
                <span class="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">Confianza ${esc(c.confidence)}</span>
              </div>
              <div class="text-[11px] text-slate-400 mt-0.5">${esc(c.confidence_detail)}</div>
              ${
                c.available
                  ? `<div class="text-xs text-slate-200 mt-1">Flete: <b>${money(c.shipping_cost)}</b> · Entrega est.: <b>${(c.delivery_probability * 100).toFixed(1)}%</b> · Utilidad est.: <b class="text-emerald-300">${money(c.expected_profit)}</b></div>`
                  : `<div class="text-xs text-rose-300 mt-1">No disponible: ${esc(c.unavailable_reason || "Sin cobertura")}</div>`
              }
            </div>
            ${
              c.available
                ? `<button onclick="window.appActions.applyCarrier(${idx})"
                    class="text-xs px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold">
                    Elegir
                  </button>`
                : ""
            }
          </div>`
          )
          .join("")}
      </div>
    </div>`;
}
