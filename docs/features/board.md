# Feature Map: Barista Board

## What the user sees
Baristas see incoming mobile coffee orders as cards in a live counter queue, showing
order number, customer name, items, price, and a `Mark ready` action button.

## How to reach it
1. Start the clean stack with `python scripts/verify.py` (seeds 40 open orders).
2. Navigate to `/board`.

## Stable selectors
- Board container: `data-testid="barista-board"`
- Order grid: `data-testid="order-grid"`
- Individual order card: `data-testid="order-card"` (has `data-status="open|ready"`)
- Ready button inside card: role `button`, accessible name `Mark ready`

## Known states
- Empty queue, normal queue (1–15 orders), busy rush (40+ open orders under 4x CPU load).

## Code
- `web/src/features/board/ui/BaristaBoard.tsx`
- `web/src/features/board/ui/OrderCard.tsx`
- `web/src/features/board/state/useOpenOrders.ts`

## Healthy looks like
- Zero console or page errors.
- Clicking `Mark ready` disables the button while the request is in flight, then flips
  `data-status="ready"` once the server confirms. Target: under 200 ms at 4x CPU throttle.
  Not yet met reliably: `measure_board.mjs` on one Linux machine measured a median of
  223 ms (166-251 ms over 5 runs), and timings vary by machine.
- A failed request shows an error (`role="alert"`) and leaves the card open.
- A poll that left before the click landed never reverts a card to `open` (the newer
  `updated_at` wins).
- Polling idle orders triggers 0 unnecessary `OrderCard` re-renders.
