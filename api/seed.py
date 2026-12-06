"""Deterministic database seeder for Two Shots Espresso."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from api.db import get_conn, get_db_path, init_db, utc_timestamp
from api.money import Money

MAX_OPEN_ORDERS = 200

DEFAULT_MENU = [
    ("Flat White", "Coffee", Money.from_dollars("4.50"), 1, "Velvety microfoam double ristretto."),
    ("Batch Brew", "Coffee", Money.from_dollars("4.00"), 1, "Single-origin washed Ethiopian filter."),
    ("Oat Cappuccino", "Coffee", Money.from_dollars("5.00"), 1, "House espresso with steamed oat milk."),
    ("Iced Long Black", "Coffee", Money.from_dollars("4.80"), 1, "Double espresso over cold filtered water."),
    (
        "Banana Bread",
        "Bakery",
        Money.from_dollars("5.50"),
        1,
        "Toasted house-baked loaf with cultured butter.",
    ),
    (
        "Almond Croissant",
        "Bakery",
        Money.from_dollars("6.20"),
        1,
        "Twice-baked sourdough croissant with frangipane.",
    ),
]

SAMPLE_DRINKS = [
    ["Flat White", "Banana Bread"],
    ["Oat Cappuccino"],
    ["Batch Brew", "Almond Croissant"],
    ["Iced Long Black"],
    ["Flat White", "Flat White"],
]

MENU_PRICES = {name: price for name, _category, price, _avail, _desc in DEFAULT_MENU}


def basket_total(items: list[str]) -> Money:
    """Price a basket from the menu in exact cents (rule BQ-012)."""
    total = Money(0)
    for name in items:
        total = total + MENU_PRICES[name]
    return total


SAMPLE_CUSTOMERS = [
    "Maya Lin",
    "Samira Patel",
    "Liam O'Connor",
    "Noah Kim",
    "Chloe Tan",
    "Elena Novak",
    "Tariq Hassan",
    "Ruby Chen",
]


def seed_database(
    *,
    cafe_slug: str = "two-shots",
    open_orders: int = 40,
    db_path: Path | None = None,
) -> dict[str, int | str]:
    """Reset the database and insert clean deterministic seed data."""
    if not 0 <= open_orders <= MAX_OPEN_ORDERS:
        raise ValueError(f"open_orders must be between 0 and {MAX_OPEN_ORDERS}")
    target = db_path or get_db_path()
    init_db(target)

    base_time = datetime(2026, 11, 20, 7, 30, 0, tzinfo=UTC)
    menu_ts = utc_timestamp(base_time)

    with get_conn(target) as conn:
        conn.execute("DELETE FROM loyalty_ledger")
        conn.execute("DELETE FROM payments")
        conn.execute("DELETE FROM orders")
        conn.execute("DELETE FROM menu_items")
        conn.execute("DELETE FROM cafes")
        cur = conn.execute(
            "INSERT INTO cafes (slug, name, notice) VALUES (?, ?, ?)",
            (
                cafe_slug,
                "Two Shots Espresso",
                "Fresh batch brew on bar every 30 minutes. Every 10th coffee is free.",
            ),
        )
        cafe_id = int(cur.lastrowid or 1)

        for name, category, price, avail, desc in DEFAULT_MENU:
            conn.execute(
                """
                INSERT INTO menu_items
                (cafe_id, name, category, price_cents, is_available, description, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (cafe_id, name, category, price.cents, avail, desc, menu_ts),
            )

        # Seed 9 historical paid orders, each with one loyalty stamp (customer 1 has 9)
        history_basket = ["Flat White"]
        history_cents = basket_total(history_basket).cents
        for idx in range(1, 10):
            ts = utc_timestamp(base_time - timedelta(days=10 - idx))
            order_cur = conn.execute(
                """
                INSERT INTO orders
                (cafe_id, order_number, customer_id, customer_name, items_json,
                 total_cents, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'ready', ?, ?)
                """,
                (cafe_id, 900 + idx, 1, "Maya Lin", json.dumps(history_basket), history_cents, ts, ts),
            )
            hist_order_id = int(order_cur.lastrowid or idx)
            conn.execute(
                """
                INSERT INTO payments (order_id, idempotency_key, amount_cents, status, attempt_count)
                VALUES (?, ?, ?, 'captured', 1)
                """,
                (hist_order_id, f"pay-hist-{idx}", history_cents),
            )
            conn.execute(
                """
                INSERT INTO loyalty_ledger (customer_id, order_id, entry_type, points, created_at)
                VALUES (?, ?, 'earn', 1, ?)
                """,
                (1, hist_order_id, ts),
            )

        # Seed current open orders (#1..#N) for the Barista Board
        for num in range(1, open_orders + 1):
            ts = utc_timestamp(base_time + timedelta(minutes=num))
            items = SAMPLE_DRINKS[(num - 1) % len(SAMPLE_DRINKS)]
            customer_name = SAMPLE_CUSTOMERS[(num - 1) % len(SAMPLE_CUSTOMERS)]
            customer_id = ((num - 1) % len(SAMPLE_CUSTOMERS)) + 2
            total_cents = basket_total(items).cents
            order_cur = conn.execute(
                """
                INSERT INTO orders
                (cafe_id, order_number, customer_id, customer_name, items_json,
                 total_cents, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)
                """,
                (
                    cafe_id,
                    num,
                    customer_id,
                    customer_name,
                    json.dumps(items),
                    total_cents,
                    ts,
                    ts,
                ),
            )
            open_order_id = int(order_cur.lastrowid or num)
            conn.execute(
                """
                INSERT INTO payments (order_id, idempotency_key, amount_cents, status, attempt_count)
                VALUES (?, ?, ?, 'pending', 1)
                """,
                (open_order_id, f"pay-open-{num}", total_cents),
            )

    return {"cafe": cafe_slug, "open_orders": open_orders, "menu_items": len(DEFAULT_MENU)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the BrewQueue SQLite database.")
    parser.add_argument("--cafe", default="two-shots", help="Cafe slug to seed")
    parser.add_argument(
        "--open-orders",
        type=int,
        default=40,
        help=f"Number of open orders (0-{MAX_OPEN_ORDERS})",
    )
    args = parser.parse_args()
    result = seed_database(cafe_slug=args.cafe, open_orders=args.open_orders)
    print(f"Seeded {result['cafe']}: {result['open_orders']} open orders, {result['menu_items']} menu items.")


if __name__ == "__main__":
    main()
