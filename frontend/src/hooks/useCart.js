"use client";

import { useState, useCallback } from "react";
import { getCart, addToCart, updateCartItem, removeCartItem } from "../lib/api";

// Manages cart state with backend price calculations and optimistic concurrency checks
export function useCart(sessionId) {
  const [cart, setCart] = useState({ lines: [], total: "0.00", version: 1 });
  const [loading, setLoading] = useState(false);
  const [staleNotice, setStaleNotice] = useState(null);
  const [cartError, setCartError] = useState(null);

  // Load current cart from backend
  const refreshCart = useCallback(async () => {
    if (!sessionId) return;
    try {
      const data = await getCart(sessionId);
      setCart(data);
    } catch (err) {
      console.error("Cart fetch error:", err);
    }
  }, [sessionId]);

  // Synchronize cart directly with server snapshot (e.g. from chat response)
  const syncCart = useCallback((serverCart) => {
    if (serverCart && typeof serverCart.version === "number") {
      setCart(serverCart);
    }
  }, []);

  // Handle optimistic concurrency conflict (409) and cart errors without throwing unhandled rejections
  const handleMutation = async (actionFn) => {
    setLoading(true);
    setStaleNotice(null);
    setCartError(null);
    try {
      const updated = await actionFn();
      setCart(updated);
      return { ok: true, reason: null };
    } catch (err) {
      if (err.status === 409 && err.detail && typeof err.detail === "object") {
        setCart(err.detail);
        const reason = "Cart was updated in another tab. We refreshed your cart.";
        setStaleNotice(reason);
        return { ok: false, reason };
      }
      const reason = err.message || "Could not update cart. Please try again.";
      setCartError(reason);
      return { ok: false, reason };
    } finally {
      setLoading(false);
    }
  };

  const addItem = (itemId, quantity = 1, specialRequest = null) =>
    handleMutation(() =>
      addToCart(sessionId, { itemId, quantity, specialRequest, expectedVersion: cart.version })
    );

  const updateItem = (itemId, quantity, specialRequest) =>
    handleMutation(() =>
      updateCartItem(sessionId, { itemId, quantity, specialRequest, expectedVersion: cart.version })
    );

  const removeItem = (itemId) =>
    handleMutation(() => removeCartItem(sessionId, itemId, cart.version));

  const resetCart = useCallback(() => {
    setCart({ lines: [], total: "0.00", version: 1 });
    setStaleNotice(null);
    setCartError(null);
  }, []);

  return { cart, loading, staleNotice, cartError, refreshCart, syncCart, addItem, updateItem, removeItem, resetCart };
}
