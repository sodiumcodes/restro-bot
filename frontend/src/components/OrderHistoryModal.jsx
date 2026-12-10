"use client";

import { useState } from "react";
import { getCustomerOrder } from "../lib/api";
import CancelOrderButton from "./CancelOrderButton";

export default function OrderHistoryModal({
  isOpen,
  onClose,
  orders = [],
  onCancelOrder,
  isCancelling = false,
}) {
  const [selectedOrder, setSelectedOrder] = useState(null);
  const [loadingOrder, setLoadingOrder] = useState(false);
  const [fetchError, setFetchError] = useState(null);

  if (!isOpen) return null;

  const handleViewOrder = async (orderSummary) => {
    setLoadingOrder(true);
    setFetchError(null);
    try {
      const fullOrder = await getCustomerOrder(orderSummary.order_id, orderSummary.access_token);
      setSelectedOrder({
        ...fullOrder,
        cafe_name: fullOrder.cafe_name || orderSummary.cafe_name,
        access_token: orderSummary.access_token,
      });
    } catch (err) {
      setFetchError("Unable to load order details right now. Please try again.");
    } finally {
      setLoadingOrder(false);
    }
  };

  const handleCancelFromModal = async (order) => {
    const updated = await onCancelOrder(order);
    if (updated) {
      setSelectedOrder({ ...updated, access_token: order.access_token });
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="w-full max-w-md bg-white rounded-xl shadow-xl overflow-hidden flex flex-col max-h-[85vh]">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-gray-200">
          <h3 className="text-sm font-bold text-gray-900">
            {selectedOrder ? `Order #${selectedOrder.order_id}` : "My Orders"}
          </h3>
          <button
            type="button"
            onClick={() => {
              if (selectedOrder) {
                setSelectedOrder(null);
                setFetchError(null);
              } else {
                onClose();
              }
            }}
            className="text-gray-400 hover:text-gray-600 text-sm font-semibold p-1"
          >
            {selectedOrder ? "← Back" : "✕"}
          </button>
        </div>

        {/* Content */}
        <div className="p-4 overflow-y-auto flex-1 text-xs">
          {fetchError && (
            <div className="mb-3 p-2.5 bg-red-50 text-red-700 rounded-lg border border-red-200">
              {fetchError}
            </div>
          )}

          {loadingOrder && (
            <div className="py-8 text-center text-gray-500">
              <div className="w-6 h-6 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mx-auto mb-2" />
              Loading order details...
            </div>
          )}

          {!loadingOrder && selectedOrder && (
            <div className="space-y-3">
              <div className="flex justify-between items-center bg-gray-50 p-2.5 rounded-lg border border-gray-200">
                <div>
                  {selectedOrder.cafe_name && (
                    <p className="text-[11px] font-bold text-indigo-700 mb-0.5">{selectedOrder.cafe_name}</p>
                  )}
                  <span className="font-semibold text-gray-800">
                    {selectedOrder.order_type === "dine_in"
                      ? `Dine-In (Table ${selectedOrder.table_number || "N/A"})`
                      : `Takeaway (${selectedOrder.contact || "N/A"})`}
                  </span>
                  <p className="text-[10px] text-gray-500 mt-0.5">
                    Status:{" "}
                    <span
                      className={`font-semibold capitalize ${
                        selectedOrder.status === "cancelled" ? "text-red-600" : "text-indigo-600"
                      }`}
                    >
                      {selectedOrder.status === "cancelled" ? "Cancelled" : selectedOrder.status}
                    </span>
                  </p>
                </div>
                <span className="font-bold text-sm text-gray-900">₹{Number(selectedOrder.total).toFixed(2)}</span>
              </div>

              <div className="border border-gray-200 rounded-lg p-2.5 space-y-1.5 divide-y divide-gray-100">
                <h4 className="text-[11px] font-bold text-gray-700 uppercase tracking-wider">Items</h4>
                {selectedOrder.items?.map((item, idx) => (
                  <div key={idx} className="pt-1.5 flex justify-between items-start">
                    <div>
                      <span className="font-medium text-gray-800">{item.quantity}x {item.item_name}</span>
                      {item.special_request && (
                        <p className="text-[10px] text-gray-500 italic">"{item.special_request}"</p>
                      )}
                    </div>
                    <span className="font-semibold text-gray-700">₹{Number(item.line_total).toFixed(2)}</span>
                  </div>
                ))}
              </div>
              {selectedOrder.status === "placed" && (
                <div className="pt-1">
                  <CancelOrderButton
                    order={selectedOrder}
                    onConfirmCancel={handleCancelFromModal}
                    isCancelling={isCancelling}
                  />
                </div>
              )}
            </div>
          )}

          {!loadingOrder && !selectedOrder && orders.length === 0 && (
            <div className="py-8 text-center text-gray-400">
              No recent orders found on this device.
            </div>
          )}

          {!loadingOrder && !selectedOrder && orders.length > 0 && (
            <div className="space-y-2">
              {orders.map((ord) => (
                <div
                  key={ord.order_id}
                  onClick={() => handleViewOrder(ord)}
                  className="p-3 border border-gray-200 rounded-lg hover:border-indigo-400 hover:bg-indigo-50/30 cursor-pointer transition-colors flex justify-between items-center"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-gray-800">Order #{ord.order_id}</span>
                      {ord.cafe_name && (
                        <span className="text-[11px] font-medium text-indigo-700">{ord.cafe_name}</span>
                      )}
                      {ord.status === "cancelled" && (
                        <span className="px-1.5 py-0.5 rounded bg-red-100 text-red-700 text-[10px] font-semibold">
                          Cancelled
                        </span>
                      )}
                    </div>
                    <div className="text-[10px] text-gray-500 mt-0.5">
                      {ord.order_type === "dine_in" ? "Dine-In" : "Takeaway"} •{" "}
                      {new Date(ord.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="font-bold text-gray-900">₹{Number(ord.total).toFixed(2)}</div>
                    <span className="text-[10px] text-indigo-600 font-medium">View details →</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
