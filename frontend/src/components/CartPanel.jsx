"use client";

import CartItem from "./CartItem";
import UnavailableItems from "./UnavailableItems";
import CancelOrderButton from "./CancelOrderButton";

// Responsive cart display rendering as bottom sheet on mobile and sidebar on desktop
export default function CartPanel({
  cart,
  staleNotice,
  cartError = null,
  isOpen,
  onClose,
  onUpdateItem,
  onRemoveItem,
  onCheckout,
  disabled,
  completedOrder = null,
  onCancelOrder = null,
  isCancelling = false,
}) {
  const isOrderPlaced = Boolean(completedOrder);
  const isCancelled = completedOrder?.status === "cancelled";
  const lines = isOrderPlaced ? (completedOrder.items || []) : (cart.lines || []);
  const hasItems = lines.length > 0;
  const unavailable = isOrderPlaced ? [] : (cart.unavailable_lines || []);
  const displayTotal = isOrderPlaced ? completedOrder.total : cart.total;

  return (
    <>
      {/* Mobile backdrop */}
      {isOpen && (
        <div
          onClick={onClose}
          className="fixed inset-0 z-30 bg-black/40 sm:hidden transition-opacity"
        />
      )}

      <aside
        className={`fixed inset-x-0 bottom-0 z-40 max-h-[85vh] sm:static sm:z-auto sm:max-h-none sm:h-full sm:w-80 bg-white border-t sm:border-t-0 sm:border-l border-gray-200 shadow-xl sm:shadow-none flex flex-col transition-transform duration-300 ${
          isOpen ? "translate-y-0" : "translate-y-full sm:translate-y-0"
        }`}
      >
        <div className="flex items-center justify-between p-4 border-b border-gray-100">
          <h3 className="text-base font-semibold text-gray-900">
            {isCancelled ? "Cancelled Order" : isOrderPlaced ? "Placed Order" : "Your Cart"}
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600 sm:hidden text-lg leading-none"
          >
            ✕
          </button>
        </div>

        {/* Stale cart warning banner */}
        {!isOrderPlaced && staleNotice && (
          <div className="p-2.5 mx-4 mt-2 bg-amber-50 border border-amber-200 rounded text-xs text-amber-800">
            {staleNotice}
          </div>
        )}

        {/* Visible cart mutation error banner */}
        {!isOrderPlaced && cartError && (
          <div className="p-2.5 mx-4 mt-2 bg-red-50 border border-red-200 rounded text-xs text-red-700">
            {cartError}
          </div>
        )}

        {/* Items list */}
        <div className="flex-1 overflow-y-auto px-4 py-2">
          <UnavailableItems items={unavailable} onRemove={onRemoveItem} disabled={disabled} />
          {!hasItems && unavailable.length === 0 ? (
            <div className="py-8 text-center text-xs text-gray-400">Your cart is currently empty.</div>
          ) : isOrderPlaced ? (
            <div className="divide-y divide-gray-100">
              {lines.map((item, idx) => (
                <div key={idx} className="py-2.5 flex justify-between items-start text-xs">
                  <div className="pr-2">
                    <span className="font-medium text-gray-800">
                      {item.quantity}x {item.item_name}
                    </span>
                    {item.special_request && (
                      <p className="text-[11px] text-gray-500 italic mt-0.5">"{item.special_request}"</p>
                    )}
                  </div>
                  <span className="font-semibold text-gray-700 shrink-0">
                    ₹{Number(item.line_total).toFixed(2)}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            lines.map((item) => (
              <CartItem
                key={item.item_id}
                item={item}
                onUpdate={onUpdateItem}
                onRemove={onRemoveItem}
                disabled={disabled}
              />
            ))
          )}
        </div>

        {/* Footer with backend total and checkout or cancel trigger */}
        <div className="p-4 border-t border-gray-100 bg-gray-50">
          <div className="flex justify-between items-center mb-3">
            <span className="text-xs text-gray-500">Order Total</span>
            <span className="text-base font-bold text-gray-900">₹{Number(displayTotal || 0).toFixed(2)}</span>
          </div>

          {isOrderPlaced ? (
            isCancelled ? (
              <div className="w-full py-2.5 px-4 bg-red-50 border border-red-200 text-red-700 text-xs font-semibold rounded-lg text-center">
                Order Cancelled
              </div>
            ) : (
              <CancelOrderButton
                order={completedOrder}
                onConfirmCancel={onCancelOrder}
                isCancelling={isCancelling}
              />
            )
          ) : (
            <button
              type="button"
              onClick={onCheckout}
              disabled={disabled || !hasItems || unavailable.length > 0}
              className="w-full py-2.5 px-4 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-sm font-semibold rounded-lg shadow-sm transition-colors"
            >
              Review & Order
            </button>
          )}
        </div>
      </aside>
    </>
  );
}
