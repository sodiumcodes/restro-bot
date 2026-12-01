"use client";

import { useState } from "react";

const DIET_BADGE_STYLES = {
  veg: { label: "VEG", cls: "bg-green-50 text-green-700 border-green-200" },
  non_veg: { label: "NON-VEG", cls: "bg-red-50 text-red-700 border-red-200" },
  egg: { label: "EGG", cls: "bg-amber-50 text-amber-700 border-amber-200" },
};

// Card rendering structured dish suggestion with illustrative image and direct cart action
export default function SuggestionCard({ item, onAdd, disabled }) {
  const [adding, setAdding] = useState(false);
  const [imgError, setImgError] = useState(false);

  const handleAdd = async () => {
    setAdding(true);
    try {
      await onAdd(item.item_id);
    } catch (e) {
      console.error("Failed to add suggestion to cart:", e);
    } finally {
      setAdding(false);
    }
  };

  const badge = DIET_BADGE_STYLES[item.diet_label] || null;

  return (
    <div className="flex flex-col justify-between p-3 bg-white border border-gray-200 rounded-lg shadow-sm hover:border-gray-300 transition-colors">
      <div>
        <div className="w-full h-28 mb-2 rounded overflow-hidden bg-gray-100 flex items-center justify-center">
          {item.image_url && !imgError ? (
            <img
              src={item.image_url}
              alt={item.name}
              loading="lazy"
              referrerPolicy="no-referrer"
              onError={() => setImgError(true)}
              className="w-full h-full object-cover"
            />
          ) : (
            <span className="text-[11px] text-gray-400">Dish photo</span>
          )}
        </div>
        <div className="flex items-start justify-between gap-2">
          <h4 className="text-sm font-semibold text-gray-900 leading-snug">{item.name}</h4>
          <span className="text-sm font-bold text-gray-800 whitespace-nowrap">₹{Number(item.price).toFixed(2)}</span>
        </div>
        {badge && (
          <span className={`inline-block mt-1 px-1.5 py-0.5 text-[10px] font-medium rounded border ${badge.cls}`}>
            {badge.label}
          </span>
        )}
        {item.description && <p className="mt-1 text-xs text-gray-600 line-clamp-2">{item.description}</p>}
      </div>

      <button
        type="button"
        onClick={handleAdd}
        disabled={disabled || adding}
        className="mt-2.5 w-full py-1 px-3 text-xs font-medium text-emerald-700 bg-emerald-50 hover:bg-emerald-100 disabled:opacity-50 border border-emerald-200 rounded transition-colors"
      >
        {adding ? "Adding..." : "+ Add to cart"}
      </button>
    </div>
  );
}
