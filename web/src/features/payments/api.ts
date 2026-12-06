export interface PaymentStatus {
  orderId: number;
  status: "pending" | "captured" | "refunded";
}

export async function getPaymentSummary(orderId: number): Promise<PaymentStatus> {
  return { orderId, status: "pending" };
}
