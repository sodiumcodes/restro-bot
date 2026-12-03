"use client";

import { useState, useEffect, useCallback } from "react";
import {
  staffLogin, staffGetOrders, staffUpdateOrderStatus,
  staffGetMenu, staffToggleAvailability, staffGetReviewItems, staffReviewItem,
} from "../../lib/api";

const STAFF_TOKEN_KEY = "cafe_staff_jwt";
const STAFF_CAFE_KEY = "cafe_staff_cafe_id";

export default function StaffPage() {
  const [token, setToken] = useState(null);
  const [cafeId, setCafeId] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [orders, setOrders] = useState([]);
  const [menu, setMenu] = useState([]);
  const [reviewItems, setReviewItems] = useState([]);

  const loadData = useCallback(async (jwt) => {
    try {
      const [o, m, r] = await Promise.all([staffGetOrders(jwt), staffGetMenu(jwt), staffGetReviewItems(jwt)]);
      setOrders(o || []);
      setMenu(m || []);
      setReviewItems(r || []);
    } catch (e) {
      if (e.status === 401) {
        window.localStorage.removeItem(STAFF_TOKEN_KEY);
        window.localStorage.removeItem(STAFF_CAFE_KEY);
        setToken(null);
      } else setError(e.message);
    }
  }, []);

  useEffect(() => {
    const saved = window.localStorage.getItem(STAFF_TOKEN_KEY);
    const savedCafe = window.localStorage.getItem(STAFF_CAFE_KEY) || "";
    if (saved) { setToken(saved); setCafeId(savedCafe); loadData(saved); }
  }, [loadData]);

  const handleLogin = async (e) => {
    e.preventDefault();
    setError("");
    try {
      const res = await staffLogin(username, password);
      window.localStorage.setItem(STAFF_TOKEN_KEY, res.access_token);
      window.localStorage.setItem(STAFF_CAFE_KEY, res.cafe_id);
      setToken(res.access_token);
      setCafeId(res.cafe_id);
      setPassword("");
      loadData(res.access_token);
    } catch (err) { setError(err.message || "Login failed"); }
  };

  if (!token) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50 p-4">
        <form onSubmit={handleLogin} className="w-full max-w-sm bg-white p-6 rounded-xl border border-gray-200 shadow-sm space-y-3">
          <h1 className="text-base font-bold text-gray-900">Staff Login</h1>
          {error && <p className="text-xs text-red-600">{error}</p>}
          <input type="text" placeholder="Username" value={username} onChange={(e) => setUsername(e.target.value)} required className="w-full text-xs px-3 py-2 border rounded-lg" />
          <input type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} required className="w-full text-xs px-3 py-2 border rounded-lg" />
          <button type="submit" className="w-full py-2 text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 rounded-lg">Sign In</button>
        </form>
      </div>
    );
  }

  return (
    <div className="max-w-4xl mx-auto p-6 space-y-6">
      <div className="flex items-center justify-between border-b pb-3">
        <h1 className="text-lg font-bold text-gray-900">Staff Portal — {cafeId}</h1>
        <button onClick={() => { window.localStorage.removeItem(STAFF_TOKEN_KEY); setToken(null); }} className="text-xs text-red-600 font-semibold">Logout</button>
      </div>
      {error && <p className="text-xs text-red-600">{error}</p>}
      <section className="space-y-2">
        <h2 className="text-sm font-semibold">Orders ({orders.length})</h2>
        {orders.map((o) => (
          <div key={o.order_id} className="p-3 border rounded-lg flex items-center justify-between text-xs">
            <span>#{o.order_id} ({o.order_type}) — ₹{o.total} — <b>{o.status}</b></span>
            <div className="flex gap-1.5">
              {["preparing", "ready", "completed"].map((s) => (
                <button key={s} onClick={() => staffUpdateOrderStatus(token, o.order_id, s).then(() => loadData(token))} className="px-2 py-1 border rounded hover:bg-gray-100">{s}</button>
              ))}
            </div>
          </div>
        ))}
      </section>
      <section className="space-y-2">
        <h2 className="text-sm font-semibold">Needs Review ({reviewItems.length})</h2>
        {reviewItems.map((it) => (
          <div key={it.id} className="p-3 border rounded-lg flex items-center justify-between text-xs gap-2">
            <span><b>{it.name}</b> — {it.diet_label} ({it.diet_reason})</span>
            <button onClick={() => staffReviewItem(token, it.id, { diet_label: it.diet_label, needs_review: false }).then(() => loadData(token))} className="px-2 py-1 bg-emerald-50 text-emerald-700 border border-emerald-200 rounded">Approve</button>
          </div>
        ))}
      </section>
      <section className="space-y-2">
        <h2 className="text-sm font-semibold">Menu Availability ({menu.length})</h2>
        {menu.map((it) => (
          <div key={it.id} className="p-2 border rounded flex items-center justify-between text-xs">
            <span>{it.name} — ₹{it.price}</span>
            <button onClick={() => staffToggleAvailability(token, it.id, !it.is_available).then(() => loadData(token))} className={`px-2 py-1 rounded border ${it.is_available ? "bg-green-50 text-green-700" : "bg-gray-100 text-gray-500"}`}>{it.is_available ? "Available" : "Unavailable"}</button>
          </div>
        ))}
      </section>
    </div>
  );
}
