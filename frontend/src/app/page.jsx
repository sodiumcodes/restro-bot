"use client";

import { useState, useEffect, useRef } from "react";
import { useSession } from "../hooks/useSession";
import { useCart } from "../hooks/useCart";
import { getSessionMessages, sendChatMessage, closeSession } from "../lib/api";
import ChatMessage, { TypingIndicator } from "../components/ChatMessage";
import CartPanel from "../components/CartPanel";
import OrderModal from "../components/OrderModal";
import OrderConfirmation from "../components/OrderConfirmation";
import OrderHistoryModal from "../components/OrderHistoryModal";

const RECENT_ORDERS_KEY = "cafe_customer_orders";

// Primary ordering page managing chat history, cart synchronization, and checkout flow
export default function OrderingPage() {
  const { sessionId, isClosed, setIsClosed, loading: sessionLoading, error: sessionError, refreshSession } = useSession();
  const { cart, staleNotice, refreshCart, syncCart, addItem, updateItem, removeItem, resetCart } = useCart(sessionId);

  const [messages, setMessages] = useState([]);
  const [inputValue, setInputValue] = useState("");
  const [sending, setSending] = useState(false);
  const [cartOpen, setCartOpen] = useState(false);
  const [checkoutOpen, setCheckoutOpen] = useState(false);
  const [completedOrder, setCompletedOrder] = useState(null);
  const [appliedPreferences, setAppliedPreferences] = useState({ dietary: null, allergens: [] });
  const [recentOrders, setRecentOrders] = useState([]);
  const [historyOpen, setHistoryOpen] = useState(false);

  const messagesEndRef = useRef(null);

  // Load recent orders from localStorage
  useEffect(() => {
    try {
      const stored = window.localStorage.getItem(RECENT_ORDERS_KEY);
      if (stored) {
        const parsed = JSON.parse(stored);
        if (Array.isArray(parsed)) setRecentOrders(parsed);
      }
    } catch (e) {
      console.warn("Could not load recent orders", e);
    }
  }, []);

  // Auto-scroll chat view to bottom when new messages or typing indicators appear
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  // Load existing conversation history and cart on session initialization/refresh
  useEffect(() => {
    if (!sessionId) return;
    refreshCart();
    getSessionMessages(sessionId)
      .then((data) => {
        if (data?.messages) {
          setMessages(data.messages);
        }
      })
      .catch((err) => console.error("Could not load message history", err));
  }, [sessionId, refreshCart]);

  // Send user message, stream response, and update suggestions, options, and cart
  const handleStartNewOrder = async () => {
    if (sessionId) {
      try {
        await closeSession(sessionId);
      } catch (e) {
        console.warn("Failed to close session on server", e);
      }
    }
    setCompletedOrder(null);
    setIsClosed(false);
    setMessages([]);
    setAppliedPreferences({ dietary: null, allergens: [] });
    setCartOpen(false);
    setCheckoutOpen(false);
    setHistoryOpen(false);
    resetCart();
    refreshSession();
  };

  const handleSendMessage = async (textOrEvent, selectedOptions = null) => {
    if (textOrEvent?.preventDefault) textOrEvent.preventDefault();
    const text = (typeof textOrEvent === "string" ? textOrEvent : inputValue).trim();
    if (!text || sending || isClosed) return;

    if (typeof textOrEvent !== "string") setInputValue("");
    setMessages((prev) => [...prev, { role: "user", content: text }]);
    setSending(true);

    if (selectedOptions?.dietary) {
      setAppliedPreferences((prev) => ({
        ...prev,
        dietary: selectedOptions.dietary === "no-preference" ? null : selectedOptions.dietary,
      }));
    }
    if (selectedOptions?.allergens) {
      const list = Array.isArray(selectedOptions.allergens) ? selectedOptions.allergens : [selectedOptions.allergens];
      setAppliedPreferences((prev) => ({
        ...prev,
        allergens: list.includes("none") ? [] : list,
      }));
    }

    try {
      const res = await sendChatMessage(sessionId, text, selectedOptions);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.response,
          suggestions: res.suggestions || [],
          options: res.options || null,
        },
      ]);
      if (res.cart) syncCart(res.cart);
    } catch (err) {
      if (err.status === 409 || err.status === 410) {
        setIsClosed(true);
        if (err.status === 410) {
          setMessages((prev) => [
            ...prev,
            { role: "assistant", content: "Your visit timed out after a period of inactivity. Please start a new order to continue!" },
          ]);
          return;
        }
      }
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: err.message || "Unable to process message right now." },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleSelectOption = (label, optionData) => {
    handleSendMessage(label, optionData);
  };

  const handleClearDietary = () => {
    handleSendMessage("I have no dietary preference", { dietary: "no-preference" });
    setAppliedPreferences((p) => ({ ...p, dietary: null }));
  };

  const handleClearAllergen = (allergen) => {
    const updated = appliedPreferences.allergens.filter((a) => a !== allergen);
    setAppliedPreferences((p) => ({ ...p, allergens: updated }));
    handleSendMessage(`Remove allergy for ${allergen}`, {
      allergens: updated.length === 0 ? ["none"] : updated,
    });
  };

  // Add item to cart with Requirement 4.1 allergen info and interactive options
  const handleAddItem = async (itemId) => {
    let matchedItem = null;
    for (const msg of messages) {
      const found = msg.suggestions?.find((s) => s.item_id === itemId);
      if (found) {
        matchedItem = found;
        break;
      }
    }
    const name = matchedItem?.name || "Item";
    const itemAllergens = matchedItem?.allergens || [];

    await addItem(itemId, 1);

    let allergenText = "";
    let options = null;

    if (itemAllergens.length > 0) {
      allergenText = `Added ${name} to your cart.\nContains: ${itemAllergens.join(", ")}.`;
      options = {
        key: "allergens",
        type: "multi_select",
        options: itemAllergens
          .map((a) => ({ label: a, value: a.toLowerCase() }))
          .concat([{ label: "None", value: "none" }]),
      };
    } else {
      allergenText = `Added ${name} to your cart.\nNo allergens listed in the menu data.`;
    }

    const conflicts = appliedPreferences.allergens.filter((a) =>
      itemAllergens.map((x) => x.toLowerCase()).includes(a.toLowerCase())
    );
    if (conflicts.length > 0) {
      allergenText = `⚠️ Warning: ${name} contains ${conflicts.join(", ")} which matches your reported allergy!\n` + allergenText;
    }

    setMessages((prev) => [
      ...prev,
      { role: "assistant", content: allergenText, options },
    ]);
  };

  const cartCount = cart.lines?.reduce((sum, item) => sum + item.quantity, 0) || 0;

  // Display visible error state with retry action if session initialization fails
  if (sessionError) {
    return (
      <div className="flex flex-col items-center justify-center min-h-screen p-6 bg-gray-50 text-center">
        <div className="w-12 h-12 bg-red-100 text-red-600 rounded-full flex items-center justify-center text-xl mb-3">
          ⚠️
        </div>
        <h2 className="text-base font-bold text-gray-900 mb-1">Unable to Connect</h2>
        <p className="text-xs text-gray-600 max-w-sm mb-4 leading-relaxed">{sessionError}</p>
        <button
          type="button"
          onClick={refreshSession}
          className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold rounded-lg shadow-sm transition-colors"
        >
          Retry Connection
        </button>
      </div>
    );
  }

  // Display clear loading indicator while session is being established
  if (sessionLoading) {
    return (
      <div className="flex flex-col items-center justify-center min-h-screen p-6 bg-gray-50 text-center">
        <div className="w-8 h-8 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mb-3" />
        <p className="text-xs text-gray-700 font-medium">Starting ordering session...</p>
        <p className="text-[11px] text-gray-400 mt-1">Connecting to cafe server</p>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-screen max-w-5xl mx-auto bg-white border-x border-gray-200">
      {/* Header with title and mobile cart toggle */}
      <header className="flex items-center justify-between px-4 py-3 border-b border-gray-200 bg-white">
        <div>
          <h1 className="text-base font-bold text-gray-900 leading-tight">Cafe Assistant</h1>
          <p className="text-[11px] text-gray-500">{isClosed ? "Ordering completed" : "Ask for recommendations or dishes"}</p>
        </div>
        <div className="flex items-center gap-2">
          {recentOrders.length > 0 && (
            <button
              type="button"
              onClick={() => setHistoryOpen(true)}
              className="relative px-2.5 py-1 text-xs font-semibold text-gray-700 bg-gray-100 hover:bg-gray-200 border border-gray-300 rounded-lg transition-colors flex items-center gap-1.5"
            >
              <span>My Orders</span>
              <span className="px-1.5 py-0.2 bg-gray-700 text-white rounded-full text-[10px] font-bold">
                {recentOrders.length}
              </span>
            </button>
          )}
          {!isClosed && !completedOrder && (
            <button
              type="button"
              onClick={() => setCartOpen((prev) => !prev)}
              className="relative px-3 py-1.5 text-xs font-semibold text-indigo-600 bg-indigo-50 border border-indigo-200 rounded-lg sm:hidden"
            >
              Cart {cartCount > 0 && <span className="ml-1 px-1.5 py-0.2 bg-indigo-600 text-white rounded-full text-[10px]">{cartCount}</span>}
            </button>
          )}
        </div>
      </header>

      {/* Main chat & cart layout */}
      <div className="flex flex-1 overflow-hidden">
        {completedOrder ? (
          <OrderConfirmation
            order={completedOrder}
            onReset={handleStartNewOrder}
          />
        ) : (
          <>
            <main className="flex-1 flex flex-col min-w-0">
              <div className="flex-1 overflow-y-auto p-4 space-y-3">
                {messages.length === 0 && (
                  <div className="text-center py-10 text-xs text-gray-400">
                    Welcome! Ask what you would like to eat or drink today.
                  </div>
                )}
                {messages.map((m, idx) => (
                  <ChatMessage
                    key={idx}
                    message={m}
                    onAddSuggestion={handleAddItem}
                    onSelectOption={handleSelectOption}
                    disabled={sending || isClosed}
                  />
                ))}
                {sending && <TypingIndicator />}
                <div ref={messagesEndRef} />
              </div>

              {/* Active applied preferences chips bar */}
              {(appliedPreferences.dietary || appliedPreferences.allergens.length > 0) && (
                <div className="px-3 py-1.5 bg-gray-50 border-t border-gray-200 flex flex-wrap items-center gap-1.5 text-xs text-gray-600">
                  <span className="font-semibold text-gray-500 text-[11px]">Active Filters:</span>
                  {appliedPreferences.dietary && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 text-[11px] font-medium border border-indigo-200">
                      {appliedPreferences.dietary}
                      <button type="button" onClick={handleClearDietary} className="hover:text-red-500 font-bold ml-0.5" title="Clear dietary preference">✕</button>
                    </span>
                  )}
                  {appliedPreferences.allergens.map((alg) => (
                    <span key={alg} className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 text-[11px] font-medium border border-amber-200">
                      No {alg}
                      <button type="button" onClick={() => handleClearAllergen(alg)} className="hover:text-red-500 font-bold ml-0.5" title="Remove allergen filter">✕</button>
                    </span>
                  ))}
                </div>
              )}

              <form onSubmit={handleSendMessage} className="p-3 border-t border-gray-200 bg-gray-50 flex gap-2">
                <input
                  type="text"
                  value={inputValue}
                  onChange={(e) => setInputValue(e.target.value)}
                  placeholder={isClosed ? "Session completed." : "Message cafe bot..."}
                  disabled={sending || isClosed}
                  maxLength={500}
                  className="flex-1 text-xs px-3 py-2 bg-white border border-gray-300 rounded-lg focus:outline-none focus:ring-1 focus:ring-indigo-500"
                />
                <button
                  type="submit"
                  disabled={sending || isClosed || !inputValue.trim()}
                  className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold rounded-lg shadow-sm transition-colors"
                >
                  Send
                </button>
              </form>
            </main>

            <CartPanel
              cart={cart}
              staleNotice={staleNotice}
              isOpen={cartOpen}
              onClose={() => setCartOpen(false)}
              onUpdateItem={updateItem}
              onRemoveItem={removeItem}
              onCheckout={() => setCheckoutOpen(true)}
              disabled={sending || isClosed}
            />
          </>
        )}
      </div>

      <OrderModal
        sessionId={sessionId}
        cart={cart}
        isOpen={checkoutOpen}
        onClose={() => setCheckoutOpen(false)}
        onSuccess={(order) => {
          setCheckoutOpen(false);
          setCompletedOrder(order);
          setIsClosed(true);

          // Save completed order info to localStorage for order history popup
          try {
            const summary = {
              order_id: order.order_id,
              access_token: order.access_token,
              order_type: order.order_type,
              table_number: order.table_number,
              contact: order.contact,
              total: order.total,
              created_at: new Date().toISOString(),
            };
            setRecentOrders((prev) => {
              const updated = [summary, ...prev.filter((o) => o.order_id !== order.order_id)].slice(0, 10);
              window.localStorage.setItem(RECENT_ORDERS_KEY, JSON.stringify(updated));
              return updated;
            });
          } catch (e) {
            console.warn("Could not save order to local storage", e);
          }
        }}
        onStaleCart={(freshCart) => syncCart(freshCart)}
      />

      <OrderHistoryModal
        isOpen={historyOpen}
        onClose={() => setHistoryOpen(false)}
        orders={recentOrders}
      />
    </div>
  );
}
