# Data Contract: Loyalty Ledger (`loyalty_ledger`)

- **Owner:** Data Engineering
- **Grain:** One row per `(order_id, entry_type)` event (`earn`, `redeem`, or `adjust`)
- **Primary Key:** `id`
- **Natural Unique Key:** `(order_id, entry_type)`

## Invariants (enforced by `tests/api/test_data_contracts.py`)
1. No customer balance (`SUM(points)`) may be negative.
2. At most one `earn` row may exist per `order_id`.
3. Every `earn` row must correspond to a `captured` or `refunded` payment.
4. Every `refunded` order with an `earn` row must have a compensating `adjust` row.
