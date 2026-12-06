export interface LoyaltyStatus {
  customer_id: number;
  points: number;
  free_coffee_ready: boolean;
  next_free_in: number;
  entries: number;
}

export function formatStampProgress(points: number): string {
  const cycle = points % 10;
  return `${cycle} / 10 stamps`;
}

export function stampsUntilFree(points: number): number {
  return 10 - (points % 10);
}

export function isTenthCoffeeFree(points: number): boolean {
  return points > 0 && points % 10 === 9;
}
