export interface OrderSummary {
  id: number;
  order_number: number;
  customer_id: number;
  customer_name: string;
  items: string[];
  total_cents: number;
  total_formatted: string;
  status: "open" | "ready" | "refunded";
  created_at: string;
  updated_at: string;
}

export async function fetchOrders(cafe = "two-shots"): Promise<OrderSummary[]> {
  const res = await fetch(`/api/orders?cafe=${encodeURIComponent(cafe)}`);
  if (!res.ok) {
    throw new Error(`Failed to load orders (${res.status})`);
  }
  const data = (await res.json()) as { orders: OrderSummary[] };
  return data.orders;
}

export async function markOrderReady(orderId: number): Promise<OrderSummary> {
  const res = await fetch(`/api/orders/${orderId}/ready`, { method: "POST" });
  if (!res.ok) {
    throw new Error(`Failed to mark order ${orderId} ready (${res.status})`);
  }
  const data = (await res.json()) as {
    id: number;
    order_number: number;
    status: "ready";
    updated_at: string;
  };
  return {
    id: data.id,
    order_number: data.order_number,
    customer_id: 0,
    customer_name: "",
    items: [],
    total_cents: 0,
    total_formatted: "",
    status: data.status,
    created_at: data.updated_at,
    updated_at: data.updated_at,
  };
}
