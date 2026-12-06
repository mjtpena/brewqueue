import { memo } from "react";
import type { OrderSummary } from "@features/orders/api";

interface OrderCardProps {
  order: OrderSummary;
  saving: boolean;
  onMarkReady: (orderId: number) => Promise<void>;
}

function OrderCardComponent({ order, saving, onMarkReady }: OrderCardProps) {
  if (typeof window !== "undefined") {
    window.__BQ_PERF__ ??= { listRenders: 0, cardRenders: 0 };
    window.__BQ_PERF__.cardRenders += 1;
  }

  const isReady = order.status === "ready";

  return (
    <article
      className={isReady ? "order-card order-card--ready" : "order-card"}
      data-testid="order-card"
      data-status={order.status}
    >
      <div className="order-card__top">
        <span className="order-card__number">Order #{order.order_number}</span>
        <span
          className={
            isReady
              ? "status-badge status-badge--ready"
              : "status-badge status-badge--open"
          }
        >
          {isReady ? "Ready" : "Open"}
        </span>
      </div>
      <div className="order-card__customer">{order.customer_name}</div>
      <ul className="order-card__items">
        {order.items.map((item, idx) => (
          <li key={`${order.id}-${idx}`}>{item}</li>
        ))}
      </ul>
      <div className="order-card__footer">
        <span className="order-card__price">{order.total_formatted}</span>
        <button
          type="button"
          className={isReady ? "btn btn--muted" : "btn btn--primary"}
          disabled={isReady || saving}
          aria-busy={saving}
          onClick={() => void onMarkReady(order.id)}
        >
          {isReady ? "Collected" : "Mark ready"}
        </button>
      </div>
    </article>
  );
}

export const OrderCard = memo(OrderCardComponent);
