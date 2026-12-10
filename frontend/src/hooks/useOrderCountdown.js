"use client";

import { useState, useEffect } from "react";

function computeInitialSeconds(order) {
  if (!order || order.status !== "placed" || !order.cancel_deadline || !order.server_time) {
    return 0;
  }
  const deadlineMs = new Date(order.cancel_deadline).getTime();
  const serverNowMs = new Date(order.server_time).getTime();
  if (Number.isNaN(deadlineMs) || Number.isNaN(serverNowMs)) return 0;
  return Math.max(0, Math.floor((deadlineMs - serverNowMs) / 1000));
}

export function formatCountdown(totalSeconds) {
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export function formatAccessibleCountdown(totalSeconds) {
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  const minPart = mins === 1 ? "1 minute" : `${mins} minutes`;
  const secPart = secs === 1 ? "1 second" : `${secs} seconds`;
  if (mins > 0) return `Cancel order, ${minPart} ${secPart} left`;
  return `Cancel order, ${secPart} left`;
}

// Tracks remaining cancellation window in seconds using server_time & cancel_deadline
export function useOrderCountdown(order) {
  const [remainingSeconds, setRemainingSeconds] = useState(() => computeInitialSeconds(order));

  useEffect(() => {
    const initial = computeInitialSeconds(order);
    setRemainingSeconds(initial);

    if (initial <= 0 || order?.status !== "placed") {
      return undefined;
    }

    const interval = setInterval(() => {
      setRemainingSeconds((prev) => {
        if (prev <= 1) {
          clearInterval(interval);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);

    return () => clearInterval(interval);
  }, [order?.order_id, order?.status, order?.cancel_deadline, order?.server_time]);

  return {
    remainingSeconds,
    canCancel: order?.status === "placed" && remainingSeconds > 0,
    formattedTime: formatCountdown(remainingSeconds),
    accessibleLabel: formatAccessibleCountdown(remainingSeconds),
  };
}
