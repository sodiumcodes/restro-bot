"use client";

// Cart lines that sold out or left the menu; ordering stays blocked until they are removed
export default function UnavailableItems({ items, onRemove, disabled }) {
  if (items.length === 0) return null;

  return (
    <div className="my-2 p-2.5 bg-amber-50 border border-amber-200 rounded">
      <p className="text-xs text-amber-800 mb-1">No longer available. Remove to continue with your order.</p>
      {items.map((item) => (
        <div key={item.item_id} className="py-1 flex items-center justify-between gap-2 text-xs">
          <span className="text-gray-700 truncate">{item.name}</span>
          <button
            type="button"
            onClick={() => onRemove(item.item_id)}
            disabled={disabled}
            className="text-red-600 hover:text-red-700 disabled:opacity-50 shrink-0"
          >
            Remove
          </button>
        </div>
      ))}
    </div>
  );
}
