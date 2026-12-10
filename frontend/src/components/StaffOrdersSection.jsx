"use client";

// Matches VALID_TRANSITIONS in backend/app/services/staff_service.py
const VALID_TRANSITIONS = {
  placed: ["preparing", "completed"],
  preparing: ["ready", "completed"],
  ready: ["completed"],
  completed: [],
  cancelled: [],
};

const STATUS_BADGE = {
  placed: "bg-blue-50 text-blue-700 border-blue-200",
  preparing: "bg-amber-50 text-amber-800 border-amber-200",
  ready: "bg-emerald-50 text-emerald-700 border-emerald-200",
  completed: "bg-gray-100 text-gray-600 border-gray-200",
  cancelled: "bg-red-50 text-red-700 border-red-200",
};

export default function StaffOrdersSection({ orders, updatingOrderId, onUpdateStatus }) {
  return (
    <section className="space-y-3">
      <h2 className="text-sm font-semibold text-gray-900">Orders ({orders.length})</h2>
      {orders.length === 0 ? (
        <p className="text-xs text-gray-400">No orders yet.</p>
      ) : (
        orders.map((o) => {
          const nextStatuses = VALID_TRANSITIONS[o.status] || [];
          const isBusy = updatingOrderId === o.order_id;
          return (
            <div key={o.order_id} className="p-4 border border-gray-200 rounded-xl bg-white shadow-sm space-y-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-bold text-gray-900">#{o.order_id}</span>
                  <span className="px-1.5 py-0.5 rounded bg-gray-100 text-gray-700">{o.order_type}</span>
                  {o.table_number && <span className="text-gray-700">Table {o.table_number}</span>}
                  {o.contact && <span className="text-gray-700">Contact: {o.contact}</span>}
                  <span className={`px-2 py-0.5 rounded border font-medium ${STATUS_BADGE[o.status] || "bg-gray-100"}`}>
                    {o.status}
                  </span>
                </div>
                <span className="font-bold text-gray-900">₹{Number(o.total).toFixed(2)}</span>
              </div>

              {Array.isArray(o.items) && o.items.length > 0 && (
                <ul className="divide-y divide-gray-100 border-t border-gray-100 pt-2">
                  {o.items.map((item, idx) => (
                    <li key={idx} className="py-1 flex justify-between gap-2">
                      <div>
                        <span className="font-medium text-gray-800">{item.quantity}x {item.item_name}</span>
                        {item.special_request && (
                          <p className="text-[11px] text-amber-800 italic">Note: "{item.special_request}"</p>
                        )}
                      </div>
                      <span className="text-gray-600 shrink-0">₹{Number(item.line_total).toFixed(2)}</span>
                    </li>
                  ))}
                </ul>
              )}

              {nextStatuses.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {nextStatuses.map((s) => (
                    <button
                      key={s}
                      type="button"
                      disabled={isBusy}
                      onClick={() => onUpdateStatus(o.order_id, s)}
                      className="px-2.5 py-1 border border-gray-300 rounded-md hover:bg-indigo-50 hover:border-indigo-300 font-medium disabled:opacity-50"
                    >
                      {isBusy ? "Updating..." : `Mark ${s}`}
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })
      )}
    </section>
  );
}
