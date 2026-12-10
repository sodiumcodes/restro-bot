"use client";

import { useState } from "react";
import { useOrderCountdown } from "../hooks/useOrderCountdown";

export default function CancelOrderButton({ order, onConfirmCancel, isCancelling = false }) {
  const [confirmOpen, setConfirmOpen] = useState(false);
  const { remainingSeconds, canCancel, formattedTime, accessibleLabel } = useOrderCountdown(order);

  if (!canCancel || remainingSeconds <= 0) {
    return null;
  }

  const handleConfirm = async () => {
    await onConfirmCancel(order);
    setConfirmOpen(false);
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setConfirmOpen(true)}
        disabled={isCancelling}
        aria-label={accessibleLabel}
        className="w-full min-h-[52px] py-2.5 px-4 bg-red-600 hover:bg-red-700 disabled:opacity-60 text-white rounded-lg shadow-sm transition-colors flex flex-col items-center justify-center leading-tight"
      >
        <span className="text-sm font-semibold">Cancel order</span>
        <span className="text-xs font-mono opacity-95 mt-0.5">{formattedTime}</span>
      </button>

      {confirmOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-xs bg-white rounded-xl shadow-xl p-4 text-center">
            <h4 className="text-sm font-bold text-gray-900 mb-1">Cancel this order?</h4>
            <p className="text-xs text-gray-500 mb-4">
              You have {formattedTime} left to cancel Order #{order.order_id}.
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setConfirmOpen(false)}
                disabled={isCancelling}
                className="flex-1 py-2 px-3 bg-gray-100 hover:bg-gray-200 disabled:opacity-50 text-gray-800 text-xs font-semibold rounded-lg transition-colors"
              >
                Keep order
              </button>
              <button
                type="button"
                onClick={handleConfirm}
                disabled={isCancelling}
                className="flex-1 py-2 px-3 bg-red-600 hover:bg-red-700 disabled:opacity-50 text-white text-xs font-semibold rounded-lg transition-colors"
              >
                {isCancelling ? "Cancelling..." : "Yes, cancel"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
