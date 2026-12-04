"use client";

import { useState, useEffect, useCallback } from "react";
import {
  staffLogin, staffGetOrders, staffUpdateOrderStatus,
  staffGetMenu, staffToggleAvailability, staffGetReviewItems, staffReviewItem,
} from "../../lib/api";
import StaffOrdersSection from "../../components/StaffOrdersSection";
import StaffMenuSection from "../../components/StaffMenuSection";

const STAFF_TOKEN_KEY = "cafe_staff_jwt";
const STAFF_CAFE_KEY = "cafe_staff_cafe_id";
const POLL_INTERVAL_MS = 15000;

export default function StaffPage() {
  const [token, setToken] = useState(null);
  const [cafeId, setCafeId] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [updatingOrderId, setUpdatingOrderId] = useState(null);
  const [busyItemId, setBusyItemId] = useState(null);
  const [orders, setOrders] = useState([]);
  const [menu, setMenu] = useState([]);
  const [reviewItems, setReviewItems] = useState([]);

  const loadData = useCallback(async (jwt) => {
    setLoading(true);
    try {
      const [o, m, r] = await Promise.all([staffGetOrders(jwt), staffGetMenu(jwt), staffGetReviewItems(jwt)]);
      setOrders(o || []);
      setMenu(m || []);
      setReviewItems(r || []);
      setError("");
    } catch (e) {
      if (e.status === 401) {
        window.localStorage.removeItem(STAFF_TOKEN_KEY);
        window.localStorage.removeItem(STAFF_CAFE_KEY);
        setToken(null);
      } else {
        setError(e.message || "Failed to load staff data.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const saved = window.localStorage.getItem(STAFF_TOKEN_KEY);
    const savedCafe = window.localStorage.getItem(STAFF_CAFE_KEY) || "";
    if (saved) {
      setToken(saved);
      setCafeId(savedCafe);
      loadData(saved);
    }
  }, [loadData]);

  // Poll orders and menu every 15s while logged in so kitchen staff see new orders automatically.
  useEffect(() => {
    if (!token) return;
    const timer = setInterval(() => loadData(token), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [token, loadData]);

  const handleLogin = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await staffLogin(username, password);
      window.localStorage.setItem(STAFF_TOKEN_KEY, res.access_token);
      window.localStorage.setItem(STAFF_CAFE_KEY, res.cafe_id);
      setToken(res.access_token);
      setCafeId(res.cafe_id);
      setPassword("");
      loadData(res.access_token);
    } catch (err) {
      setError(err.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const handleUpdateStatus = async (orderId, nextStatus) => {
    setError("");
    setUpdatingOrderId(orderId);
    try {
      await staffUpdateOrderStatus(token, orderId, nextStatus);
      await loadData(token);
    } catch (err) {
      setError(err.message || "Could not update order status.");
    } finally {
      setUpdatingOrderId(null);
    }
  };

  const handleApproveReview = async (item) => {
    setError("");
    setBusyItemId(item.id);
    try {
      await staffReviewItem(token, item.id, { diet_label: item.diet_label, needs_review: false });
      await loadData(token);
    } catch (err) {
      setError(err.message || "Could not approve item.");
    } finally {
      setBusyItemId(null);
    }
  };

  const handleToggleAvailability = async (item) => {
    setError("");
    setBusyItemId(item.id);
    try {
      await staffToggleAvailability(token, item.id, !item.is_available);
      await loadData(token);
    } catch (err) {
      setError(err.message || "Could not update item availability.");
    } finally {
      setBusyItemId(null);
    }
  };

  if (!token) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50 p-4">
        <form onSubmit={handleLogin} className="w-full max-w-sm bg-white p-6 rounded-xl border border-gray-200 shadow-sm space-y-3">
          <h1 className="text-base font-bold text-gray-900">Staff Login</h1>
          {error && <p className="text-xs text-red-600">{error}</p>}
          <input type="text" placeholder="Username" value={username} onChange={(e) => setUsername(e.target.value)} required className="w-full text-xs px-3 py-2 border rounded-lg" />
          <input type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} required className="w-full text-xs px-3 py-2 border rounded-lg" />
          <button type="submit" disabled={loading} className="w-full py-2 text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 rounded-lg">
            {loading ? "Signing In..." : "Sign In"}
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="max-w-4xl mx-auto p-6 space-y-6">
      <div className="flex items-center justify-between border-b pb-3">
        <h1 className="text-lg font-bold text-gray-900">Staff Portal — {cafeId}</h1>
        <div className="flex items-center gap-3">
          <button type="button" onClick={() => loadData(token)} disabled={loading} className="text-xs text-indigo-600 font-medium disabled:opacity-50">
            {loading ? "Refreshing..." : "Refresh"}
          </button>
          <button type="button" onClick={() => { window.localStorage.removeItem(STAFF_TOKEN_KEY); window.localStorage.removeItem(STAFF_CAFE_KEY); setToken(null); }} className="text-xs text-red-600 font-semibold">
            Logout
          </button>
        </div>
      </div>

      {error && (
        <div className="p-2.5 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700">
          {error}
        </div>
      )}

      <StaffOrdersSection orders={orders} updatingOrderId={updatingOrderId} onUpdateStatus={handleUpdateStatus} />
      <StaffMenuSection
        reviewItems={reviewItems}
        menu={menu}
        busyItemId={busyItemId}
        onApproveReview={handleApproveReview}
        onToggleAvailability={handleToggleAvailability}
      />
    </div>
  );
}
