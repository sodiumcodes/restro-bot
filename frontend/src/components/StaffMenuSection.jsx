"use client";

export default function StaffMenuSection({
  reviewItems,
  menu,
  busyItemId,
  onApproveReview,
  onToggleAvailability,
}) {
  return (
    <>
      <section className="space-y-2">
        <h2 className="text-sm font-semibold text-gray-900">Needs Review ({reviewItems.length})</h2>
        {reviewItems.map((it) => (
          <div key={it.id} className="p-3 border border-gray-200 rounded-lg bg-white flex items-center justify-between text-xs gap-2">
            <span><b>{it.name}</b> — {it.diet_label} ({it.diet_reason})</span>
            <button
              type="button"
              disabled={busyItemId === it.id}
              onClick={() => onApproveReview(it)}
              className="px-2.5 py-1 bg-emerald-50 text-emerald-700 border border-emerald-200 rounded disabled:opacity-50"
            >
              {busyItemId === it.id ? "Saving..." : "Approve"}
            </button>
          </div>
        ))}
      </section>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold text-gray-900">Menu Availability ({menu.length})</h2>
        {menu.map((it) => (
          <div key={it.id} className="p-2.5 border border-gray-200 rounded-lg bg-white flex items-center justify-between text-xs">
            <span>{it.name} — ₹{Number(it.price).toFixed(2)}</span>
            <button
              type="button"
              disabled={busyItemId === it.id}
              onClick={() => onToggleAvailability(it)}
              className={`px-2.5 py-1 rounded border disabled:opacity-50 ${
                it.is_available ? "bg-green-50 text-green-700 border-green-200" : "bg-gray-100 text-gray-500 border-gray-200"
              }`}
            >
              {busyItemId === it.id ? "Saving..." : it.is_available ? "Available" : "Unavailable"}
            </button>
          </div>
        ))}
      </section>
    </>
  );
}
