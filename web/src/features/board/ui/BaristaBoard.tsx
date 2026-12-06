import { useState } from "react";
import { OrderCard } from "./OrderCard";
import { useOpenOrders } from "../state/useOpenOrders";

export function BaristaBoard() {
  const naivePoll =
    typeof window !== "undefined" &&
    new URLSearchParams(window.location.search).get("naivePoll") === "1";

  const { orders, loading, error, savingIds, markReady } = useOpenOrders(naivePoll);
  const [filter, setFilter] = useState<"all" | "open" | "ready">("all");

  if (typeof window !== "undefined") {
    window.__BQ_PERF__ ??= { listRenders: 0, cardRenders: 0 };
    window.__BQ_PERF__.listRenders += 1;
  }

  const visibleOrders = orders.filter((o) =>
    filter === "all" ? true : o.status === filter
  );
  const openCount = orders.filter((o) => o.status === "open").length;
  const readyCount = orders.filter((o) => o.status === "ready").length;

  return (
    <section className="page-shell" data-testid="barista-board">
      <header className="board-toolbar">
        <div>
          <h1>Barista Board — Two Shots Espresso</h1>
          <p className="subtitle">
            {openCount} open · {readyCount} ready · Polling mode:{" "}
            <strong>{naivePoll ? "Naive full replace" : "Timestamp merge + memo"}</strong>
          </p>
        </div>
        <div className="filter-group" role="tablist" aria-label="Order filter">
          {(["all", "open", "ready"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              className={filter === tab ? "tab tab--active" : "tab"}
              onClick={() => setFilter(tab)}
            >
              {tab === "all" ? `All (${orders.length})` : tab === "open" ? `Open (${openCount})` : `Ready (${readyCount})`}
            </button>
          ))}
        </div>
      </header>

      {error && (
        <div className="alert alert--error" role="alert">
          {error}
        </div>
      )}
      {loading && <p className="empty-state">Loading counter queue...</p>}

      <div className="order-grid" data-testid="order-grid">
        {visibleOrders.map((order) => (
          <OrderCard
            key={order.id}
            order={order}
            saving={savingIds.has(order.id) && order.status !== "ready"}
            onMarkReady={markReady}
          />
        ))}
      </div>
    </section>
  );
}
