import { useCallback, useEffect, useRef, useState } from "react";
import { fetchOrders, markOrderReady, type OrderSummary } from "@features/orders/api";

declare global {
  interface Window {
    __BQ_PERF__?: {
      listRenders: number;
      cardRenders: number;
    };
  }
}

function mergeOrdersByTimestamp(
  prev: OrderSummary[],
  next: OrderSummary[]
): OrderSummary[] {
  const prevById = new Map(prev.map((order) => [order.id, order]));
  let changed = prev.length !== next.length;
  const merged = next.map((item) => {
    const existing = prevById.get(item.id);
    // Keep what we have unless the server copy is strictly newer: a poll
    // that left before "Mark ready" landed must not revert the card.
    if (existing && existing.updated_at >= item.updated_at) {
      return existing;
    }
    changed = true;
    return item;
  });
  return changed ? merged : prev;
}

export function useOpenOrders(naivePoll = false) {
  const [orders, setOrders] = useState<OrderSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [savingIds, setSavingIds] = useState<ReadonlySet<number>>(new Set());
  const pollInFlight = useRef(false);

  const loadOrders = useCallback(async () => {
    // Never stack polls: a slow response must not race a newer one.
    // (?naivePoll=1 keeps the old fire-every-tick behavior for the demo.)
    if (!naivePoll && pollInFlight.current) return;
    pollInFlight.current = true;
    try {
      const fresh = await fetchOrders("two-shots");
      setOrders((prev) => (naivePoll ? fresh : mergeOrdersByTimestamp(prev, fresh)));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load orders");
    } finally {
      pollInFlight.current = false;
      setLoading(false);
    }
  }, [naivePoll]);

  useEffect(() => {
    void loadOrders();
    const timer = window.setInterval(() => {
      void loadOrders();
    }, 1000);
    return () => window.clearInterval(timer);
  }, [loadOrders]);

  const handleMarkReady = useCallback(async (orderId: number) => {
    setSavingIds((prev) => new Set(prev).add(orderId));
    setActionError(null);
    try {
      const updated = await markOrderReady(orderId);
      setOrders((prev) =>
        mergeOrdersByTimestamp(
          prev,
          prev.map((order) =>
            order.id === orderId
              ? { ...order, status: updated.status, updated_at: updated.updated_at }
              : order
          )
        )
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to mark order ready");
    } finally {
      setSavingIds((prev) => {
        const next = new Set(prev);
        next.delete(orderId);
        return next;
      });
    }
  }, []);

  return {
    orders,
    loading,
    error: actionError ?? error,
    savingIds,
    markReady: handleMarkReady,
  };
}
