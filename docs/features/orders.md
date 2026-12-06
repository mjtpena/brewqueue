# Feature Map: Orders API Client

## Purpose
Typed frontend client (`web/src/features/orders/api.ts`) used by `board` to list orders
and transition an order to `ready` via `POST /api/orders/{id}/ready`.

## Rules the API enforces
- Changes need a staff token (`Authorization: Bearer ...`, see `api/auth.py`): baristas
  may mark ready and take payment; only owners may refund or edit the menu.
- A refunded order cannot be marked ready; an order without a payment record, or an
  unpaid order being refunded, gets `409`. Repeating `ready` or `refund` is harmless.

## Code
- `web/src/features/orders/api.ts`
- `api/routes/orders.py`
