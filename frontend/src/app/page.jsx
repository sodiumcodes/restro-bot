"use client";

import { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "../hooks/useSession";
import { useCart } from "../hooks/useCart";
import { getCafes, getSessionMessages, sendChatMessage, closeSession, getCustomerOrder, cancelCustomerOrder } from "../lib/api";
import ChatMessage, { TypingIndicator } from "../components/ChatMessage";
import CartPanel from "../components/CartPanel";
import OrderModal from "../components/OrderModal";
import OrderConfirmation from "../components/OrderConfirmation";
import OrderHistoryModal from "../components/OrderHistoryModal";

const ACTIVE_ORDER_KEY = "cafe_active_order";
const RECENT_ORDERS_KEY = "cafe_customer_orders";

function getFriendlyCancelError(err) {
  if (err?.status === 409) {
    return "Sorry, this order can no longer be cancelled — the 2-minute window has closed or the kitchen has already started preparing it.";
  }
  if (err?.status === 404) {
    return "We couldn't find that order anymore. Please check with our staff.";
  }
  if (err?.status === 429) {
    return "Too many requests right now — please wait a moment and try again.";
  }
  return "We're having trouble reaching the cafe server right now. Please try again in a moment.";
}

function toCafeSlug(name) {
  return (name || "")
    .toLowerCase()
    .replace(/&/g, "and")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

// Primary ordering page managing cafe selection, chat history, cart synchronization, and checkout flow
export default function OrderingPage({ initialSlug = null }) {
  const router = useRouter();
  const [cafes, setCafes] = useState([]);
  const [cafesLoading, setCafesLoading] = useState(true);
  const [activeCafe, setActiveCafe] = useState(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const requestedId = (params.get("cafe") || "").trim().toUpperCase();
    const slug = (initialSlug || "").trim().toLowerCase();
    getCafes()
      .then((list) => {
        const items = list || [];
        setCafes(items);
        const match = slug
          ? items.find((c) => toCafeSlug(c.name) === slug)
          : items.find((c) => c.id.toUpperCase() === requestedId);
        if (match && !slug && requestedId) {
          router.replace(`/${toCafeSlug(match.name)}`);
        }
        setActiveCafe(match || null);
      })
      .catch((err) => console.error("Failed to load cafes", err))
      .finally(() => setCafesLoading(false));
  }, [initialSlug, router]);

  const handleSelectCafe = (cafe) => {
    if (!cafe || cafe.id === activeCafe?.id) return;
    setMessages([]);
    setAppliedPreferences({ dietary: null, allergens: [] });
    setCompletedOrder(null);
    setOrderNotice(null);
    setIsClosed(false);
    resetCart();
    setActiveCafe(cafe);
    router.push(`/${toCafeSlug(cafe.name)}`);
  };

  const { sessionId, isClosed, setIsClosed, loading: sessionLoading, error: sessionError, refreshSession } = useSession(activeCafe?.id);
  const { cart, staleNotice, cartError, refreshCart, syncCart, addItem, updateItem, removeItem, resetCart } = useCart(sessionId);

  const [messages, setMessages] = useState([]);
  const [inputValue, setInputValue] = useState("");
  const [sending, setSending] = useState(false);
  const [cartOpen, setCartOpen] = useState(false);
  const [checkoutOpen, setCheckoutOpen] = useState(false);
  const [completedOrder, setCompletedOrder] = useState(null);
  const [orderNotice, setOrderNotice] = useState(null);
  const [isCancelling, setIsCancelling] = useState(false);
  const [appliedPreferences, setAppliedPreferences] = useState({ dietary: null, allergens: [] });
  const [recentOrders, setRecentOrders] = useState([]);
  const [historyOpen, setHistoryOpen] = useState(false);

  const messagesEndRef = useRef(null);

  // Restore recent orders and any in-window active order on page load/refresh
  useEffect(() => {
    try {
      const storedRecent = window.localStorage.getItem(RECENT_ORDERS_KEY);
      if (storedRecent) {
        const parsed = JSON.parse(storedRecent);
        if (Array.isArray(parsed)) setRecentOrders(parsed);
      }

      const storedActive = window.localStorage.getItem(ACTIVE_ORDER_KEY);
      if (storedActive) {
        const { order_id, access_token } = JSON.parse(storedActive);
        if (order_id && access_token) {
          getCustomerOrder(order_id, access_token)
            .then((freshOrder) => {
              const deadlineMs = freshOrder.cancel_deadline ? new Date(freshOrder.cancel_deadline).getTime() : 0;
              const serverMs = freshOrder.server_time ? new Date(freshOrder.server_time).getTime() : Date.now();
              if (freshOrder.status === "placed" && deadlineMs > serverMs) {
                setCompletedOrder({ ...freshOrder, access_token });
              } else {
                window.localStorage.removeItem(ACTIVE_ORDER_KEY);
              }
            })
            .catch(() => {
              window.localStorage.removeItem(ACTIVE_ORDER_KEY);
            });
        }
      }
    } catch (e) {
      console.warn("Could not restore order state", e);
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
    try {
      window.localStorage.removeItem(ACTIVE_ORDER_KEY);
    } catch (e) {}
    setCompletedOrder(null);
    setOrderNotice(null);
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

  const handleCancelOrder = async (targetOrder) => {
    if (!targetOrder?.order_id || !targetOrder?.access_token || isCancelling) return null;
    setIsCancelling(true);
    setOrderNotice(null);
    try {
      const updated = await cancelCustomerOrder(targetOrder.order_id, targetOrder.access_token);
      const updatedWithToken = { ...updated, access_token: targetOrder.access_token };

      if (completedOrder?.order_id === updated.order_id) {
        setCompletedOrder(updatedWithToken);
        setOrderNotice("Your order has been cancelled. You're welcome to start a new order whenever you're ready!");
      }

      try {
        window.localStorage.removeItem(ACTIVE_ORDER_KEY);
        setRecentOrders((prev) => {
          const next = prev.map((o) =>
            o.order_id === updated.order_id ? { ...o, status: updated.status } : o
          );
          window.localStorage.setItem(RECENT_ORDERS_KEY, JSON.stringify(next));
          return next;
        });
      } catch (e) {}

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: "Your order has been cancelled. You're welcome to start a new order whenever you're ready!",
        },
      ]);
      return updatedWithToken;
    } catch (err) {
      const friendly = getFriendlyCancelError(err);
      setOrderNotice(friendly);
      setMessages((prev) => [...prev, { role: "assistant", content: friendly }]);
      return null;
    } finally {
      setIsCancelling(false);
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

    const result = await addItem(itemId, 1);
    if (!result?.ok) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: result?.reason || `Could not add ${name} to your cart.` },
      ]);
      return;
    }

    let allergenText = "";

    if (itemAllergens.length > 0) {
      allergenText = `Added ${name} to your cart.\nContains: ${itemAllergens.join(", ")}.`;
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
      { role: "assistant", content: allergenText },
    ]);
  };

  const cartCount = cart.lines?.reduce((sum, item) => sum + item.quantity, 0) || 0;

  if (cafesLoading) {
    return (
      <div className="flex flex-col items-center justify-center min-h-screen p-6 bg-gray-50 text-center">
        <div className="w-8 h-8 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mb-3" />
        <p className="text-xs text-gray-700 font-medium">Loading cafes...</p>
      </div>
    );
  }

  // Show a simple cafe picker when ?cafe= is missing or invalid
  if (!activeCafe) {
    return (
      <div className="flex flex-col items-center justify-center min-h-screen p-6 bg-gray-50">
        <div className="w-full max-w-md bg-white border border-gray-200 rounded-xl p-6 shadow-sm">
          <h1 className="text-lg font-bold text-gray-900">Choose a Cafe</h1>
          <p className="text-xs text-gray-500 mt-1 mb-4">Select a cafe to start ordering.</p>
          <div className="space-y-2.5">
            {cafes.map((cafe) => (
              <button
                key={cafe.id}
                type="button"
                onClick={() => handleSelectCafe(cafe)}
                className="w-full text-left p-3 border border-gray-200 hover:border-indigo-400 hover:bg-indigo-50/40 rounded-lg transition-colors"
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-gray-900">{cafe.name}</span>
                  {cafe.cuisine && <span className="text-[11px] text-indigo-600 font-medium">{cafe.cuisine}</span>}
                </div>
                {cafe.tagline && <p className="text-xs text-gray-600 mt-1">{cafe.tagline}</p>}
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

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
      {/* Header with title, My Orders, and mobile cart toggle */}
      <header className="flex items-center justify-between px-4 py-3 border-b border-gray-200 bg-white">
        <div>
          <select
            aria-label="Switch cafe"
            value={activeCafe.id}
            onChange={(e) => {
              const next = cafes.find((c) => c.id === e.target.value);
              if (next) handleSelectCafe(next);
            }}
            className="text-base font-bold text-gray-900 bg-transparent border border-gray-200 rounded-md px-2 py-0.5 pr-6 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer"
          >
            {cafes.map((cafe) => (
              <option key={cafe.id} value={cafe.id}>
                {cafe.name}
              </option>
            ))}
          </select>
          <p className="text-[11px] text-gray-500 mt-0.5">{isClosed || completedOrder ? "Ordering completed" : activeCafe.tagline || "Ask for recommendations or dishes"}</p>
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
          <button
            type="button"
            onClick={() => setCartOpen((prev) => !prev)}
            className="relative px-3 py-1.5 text-xs font-semibold text-indigo-600 bg-indigo-50 border border-indigo-200 rounded-lg sm:hidden"
          >
            {completedOrder ? "Order" : "Cart"}{" "}
            {!completedOrder && cartCount > 0 && (
              <span className="ml-1 px-1.5 py-0.2 bg-indigo-600 text-white rounded-full text-[10px]">{cartCount}</span>
            )}
          </button>
        </div>
      </header>

      {/* Main chat & cart layout */}
      <div className="flex flex-1 overflow-hidden">
        {completedOrder ? (
          <OrderConfirmation
            order={completedOrder}
            notice={orderNotice}
            onReset={handleStartNewOrder}
          />
        ) : (
          <main className="flex-1 flex flex-col min-w-0">
            <div className="flex-1 overflow-y-auto p-4 space-y-3">
              {messages.length === 0 && (
                <div className="text-center py-10 text-xs text-gray-500 space-y-1">
                  <p className="font-semibold text-gray-700">Welcome to {activeCafe.name}!</p>
                  {activeCafe.tagline && <p>{activeCafe.tagline}</p>}
                  <p className="text-gray-400">Ask what you would like to eat or drink today.</p>
                </div>
              )}
              {messages.map((m, idx) => {
                // Only the latest assistant message's option chips should remain clickable.
                const isLatestAssistant =
                  m.role === "assistant" &&
                  idx === messages.findLastIndex((msg) => msg.role === "assistant");
                return (
                  <ChatMessage
                    key={idx}
                    message={m}
                    onAddSuggestion={handleAddItem}
                    onSelectOption={handleSelectOption}
                    isLatestAssistant={isLatestAssistant}
                    disabled={sending || isClosed}
                  />
                );
              })}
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
        )}

        <CartPanel
          cart={cart}
          staleNotice={staleNotice}
          cartError={cartError}
          isOpen={cartOpen}
          onClose={() => setCartOpen(false)}
          onUpdateItem={updateItem}
          onRemoveItem={removeItem}
          onCheckout={() => setCheckoutOpen(true)}
          disabled={sending || isClosed}
          completedOrder={completedOrder}
          onCancelOrder={handleCancelOrder}
          isCancelling={isCancelling}
        />
      </div>

      <OrderModal
        sessionId={sessionId}
        cart={cart}
        isOpen={checkoutOpen}
        onClose={() => setCheckoutOpen(false)}
        onSuccess={(order) => {
          setCheckoutOpen(false);
          setCompletedOrder(order);
          setOrderNotice(null);
          setIsClosed(true);

          // Save active order (for 2-min cancel restore) and recent order history
          try {
            if (order.access_token) {
              window.localStorage.setItem(
                ACTIVE_ORDER_KEY,
                JSON.stringify({ order_id: order.order_id, access_token: order.access_token })
              );
            }
            const summary = {
              order_id: order.order_id,
              cafe_name: order.cafe_name || activeCafe?.name || "",
              access_token: order.access_token,
              order_type: order.order_type,
              table_number: order.table_number,
              contact: order.contact,
              status: order.status,
              total: order.total,
              created_at: order.created_at || new Date().toISOString(),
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
        onCancelOrder={handleCancelOrder}
        isCancelling={isCancelling}
      />
    </div>
  );
}
