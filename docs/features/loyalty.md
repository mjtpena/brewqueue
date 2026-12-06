# Feature Map: Loyalty Program

## What the user sees
Customers see their stamp progress (`9 / 10 stamps`) and `Next coffee free` badge on
the Mobile Menu header.

## Stable selectors
- Loyalty stamp pill: `data-testid="loyalty-badge"`

## Code
- `web/src/features/loyalty/ui/PointsBadge.tsx`
- `web/src/features/loyalty/logic/stamps.ts`
- `web/src/features/loyalty/api.ts`
- `api/routes/loyalty.py`

## Healthy looks like
- Payment retries never double-award `earn` entries (`UNIQUE(order_id, entry_type)`).
- Refunds record a matching `adjust` row so balances stay accurate.
