export async function submitDirectCharge(orderId: number, cents: number): Promise<void> {
  // Restricted internal module: UI components must never import this directly (BQ-007).
  await fetch(`/api/orders/${orderId}/pay`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ amount_cents: cents }),
  });
}
