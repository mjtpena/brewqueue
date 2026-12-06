# Feature Map: Payments Boundary

## Purpose
Encapsulates payment status summaries via `web/src/features/payments/api.ts`.
Internal payment client code in `web/src/features/payments/internal/` is restricted
under rule `BQ-007` and must never be imported from UI modules.

## Code
- `web/src/features/payments/api.ts`
- `web/src/features/payments/internal/chargeClient.ts`
- `api/services/payments.py`
