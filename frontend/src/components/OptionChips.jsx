"use client";

import { useState } from "react";

// Interactive option chips for single_select (dietary) and multi_select (allergens) prompts
export default function OptionChips({ optionGroup, onSelect, disabled }) {
  const [selected, setSelected] = useState([]);

  if (!optionGroup || !Array.isArray(optionGroup.options) || optionGroup.options.length === 0) {
    return null;
  }

  const isMulti = optionGroup.type === "multi_select";

  const handleToggle = (opt) => {
    if (disabled) return;
    if (!isMulti) {
      onSelect?.(opt.label, { [optionGroup.key]: opt.value });
      return;
    }

    setSelected((prev) => {
      const exists = prev.includes(opt.value);
      // "none" is mutually exclusive with all specific allergen selections.
      if (opt.value === "none") {
        return exists ? [] : ["none"];
      }
      const withoutNone = prev.filter((v) => v !== "none");
      return exists ? withoutNone.filter((v) => v !== opt.value) : [...withoutNone, opt.value];
    });
  };

  const handleConfirm = () => {
    if (disabled || selected.length === 0) return;
    const labels = optionGroup.options
      .filter((o) => selected.includes(o.value))
      .map((o) => o.label);
    onSelect?.(labels.join(", "), { [optionGroup.key]: selected });
  };

  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5 max-w-[90%]">
      {optionGroup.options.map((opt) => {
        const isSelected = isMulti && selected.includes(opt.value);
        return (
          <button
            key={opt.value}
            type="button"
            disabled={disabled}
            onClick={() => handleToggle(opt)}
            className={`px-3 py-1.5 rounded-full text-xs font-medium border transition-colors ${
              isSelected
                ? "bg-indigo-600 text-white border-indigo-600"
                : "bg-white text-gray-700 border-gray-300 hover:border-indigo-400 hover:text-indigo-700"
            } disabled:opacity-50 disabled:cursor-not-allowed`}
          >
            {opt.label}
          </button>
        );
      })}
      {isMulti && (
        <button
          type="button"
          disabled={disabled || selected.length === 0}
          onClick={handleConfirm}
          className="px-3 py-1.5 rounded-full text-xs font-semibold bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-40 disabled:cursor-not-allowed"
        >
          Confirm
        </button>
      )}
    </div>
  );
}
