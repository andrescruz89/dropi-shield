import { apiFetch, esc, money } from "./api.js";

export async function loadCatalog() {
  const data = await apiFetch("/api/products");
  renderCatalog(data.products || []);
  return data.products || [];
}

export function renderCatalog(products) {
  const tbody = document.getElementById("catalogTableBody");
  if (!tbody) return;

  if (!products.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="py-8 text-center text-slate-400">No hay productos en el catálogo.</td></tr>`;
    return;
  }

  tbody.innerHTML = products
    .map((p) => {
      const history = p.dropi_id_history || [];
      const prevEntry = history.length > 1 ? history[history.length - 2] : null;
      const idHtml = prevEntry
        ? `<div class="flex items-center gap-1.5">
             <span class="line-through text-slate-500 text-xs">#${esc(prevEntry.id)}</span>
             <span class="text-emerald-300 font-bold">#${esc(p.dropi_product_id)}</span>
           </div>`
        : `<span class="font-mono text-slate-200 font-semibold">#${esc(p.dropi_product_id)}</span>`;

      let statusBadge = `<span class="text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">Activo</span>`;
      if (p.status === "PRICE_CHANGED") {
        const sign = (p.price_diff_usd || 0) >= 0 ? "+" : "";
        statusBadge = `<span class="text-[11px] px-2 py-0.5 rounded-full bg-rose-500/15 text-rose-300 border border-rose-500/30 font-semibold">Precio cambió (${sign}${money(p.price_diff_usd)} / ${sign}${p.price_diff_pct ?? 0}%)</span>`;
      } else if (p.status === "OUT_OF_STOCK") {
        statusBadge = `<span class="text-[11px] px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 font-semibold">Sin stock</span>`;
      }

      const historyRows = history
        .map(
          (h) =>
            `<li class="text-[11px] text-slate-300">ID <b>#${esc(h.id)}</b> · Costo ${money(h.costo)} · <span class="text-slate-400">${esc(h.motivo)}</span></li>`
        )
        .join("");

      return `
        <tr class="border-b border-slate-800/80 hover:bg-slate-800/30 transition">
          <td class="py-3 px-3">
            <div class="flex items-center gap-3">
              <img src="${esc(p.image_url)}" alt="${esc(p.name)}" class="w-11 h-11 rounded-lg object-cover bg-slate-800 border border-slate-700" onerror="this.style.display='none'" />
              <div>
                <div class="font-medium text-white text-sm">${esc(p.name)}</div>
                <div class="text-[11px] text-slate-400">${esc(p.sku)} · ${esc(p.category)}</div>
              </div>
            </div>
          </td>
          <td class="py-3 px-3">
            ${idHtml}
            ${
              history.length > 1
                ? `<details class="mt-1"><summary class="text-[10px] text-indigo-300 cursor-pointer">Ver historial (${history.length})</summary><ul class="mt-1 space-y-0.5 pl-2 border-l border-slate-700">${historyRows}</ul></details>`
                : ""
            }
          </td>
          <td class="py-3 px-3">
            <div class="flex items-center gap-1.5">
              <input type="number" step="0.01" value="${Number(p.supplier_cost).toFixed(2)}"
                id="costInput-${esc(p.sku)}"
                class="w-20 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-white" />
              <button onclick="window.appActions.saveProductCost('${esc(p.sku)}')"
                class="text-[11px] px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200" title="Guardar costo configurado">💾</button>
            </div>
          </td>
          <td class="py-3 px-3 text-sm ${p.status === "PRICE_CHANGED" ? "text-rose-300 font-semibold" : "text-slate-200"}">
            ${p.dropi_live_price !== null ? money(p.dropi_live_price) : '<span class="text-xs text-slate-500">Sin refrescar</span>'}
          </td>
          <td class="py-3 px-3 text-sm text-white font-medium">${money(p.sale_price)}</td>
          <td class="py-3 px-3 text-sm ${p.gross_margin_usd > 0 ? "text-emerald-300" : "text-rose-300"} font-semibold">${money(p.gross_margin_usd)}</td>
          <td class="py-3 px-3">${statusBadge}</td>
        </tr>`;
    })
    .join("");
}
