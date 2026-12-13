import { apiFetch, esc, money } from "./api.js";

export async function loadOrders(selectedOrderId, onSelectOrder) {
  const data = await apiFetch("/api/orders");
  const orders = data.orders || [];
  renderOrderList(orders, selectedOrderId, onSelectOrder);
  return orders;
}

function statusPill(status) {
  const map = {
    RECIBIDA: "bg-sky-500/15 text-sky-300 border-sky-500/30",
    EN_REVISION: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    LISTA: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
    CREADA: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  };
  const cls = map[status] || "bg-slate-800 text-slate-300 border-slate-700";
  return `<span class="text-[10px] px-2 py-0.5 rounded-full border font-semibold ${cls}">${esc(status)}</span>`;
}

export function renderOrderList(orders, selectedId, onSelectOrder) {
  const box = document.getElementById("ordersList");
  if (!box) return;

  if (!orders.length) {
    box.innerHTML = `<div class="text-xs text-slate-400 py-4 text-center">No hay órdenes aún. Crea una arriba con los escenarios de demo o el formulario.</div>`;
    return;
  }

  box.innerHTML = orders
    .map((o) => {
      const active = o.id === selectedId ? "border-orange-500 bg-slate-800/70" : "border-slate-800 bg-slate-900/70 hover:border-slate-700";
      const prof = o.current_profitability?.expected_profit;
      return `
        <button onclick="window.appActions.selectOrder('${esc(o.id)}')"
          class="w-full text-left p-3 rounded-xl border transition ${active}">
          <div class="flex items-center justify-between gap-2 mb-1">
            <span class="font-mono text-xs font-bold text-white">${esc(o.id)}</span>
            ${statusPill(o.status)}
          </div>
          <div class="text-xs text-slate-200 font-medium truncate">${esc(o.draft.product_name)}</div>
          <div class="text-[11px] text-slate-400 mt-0.5">${esc(o.masked_customer)} · ${esc(o.city)} · COD ${money(o.draft.total_cod)}</div>
          <div class="flex items-center justify-between mt-1.5 text-[11px]">
            <span class="text-slate-500 truncate">${esc(o.scenario_tag || "Manual")}</span>
            <span class="${(prof ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"} font-semibold">Ut. est: ${money(prof)}</span>
          </div>
        </button>`;
    })
    .join("");
}
