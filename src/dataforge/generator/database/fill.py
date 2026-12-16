"""Fill an empty database years of order history, as a first import from an older system."""

import random
from datetime import datetime, timedelta

import psycopg

from dataforge.errors import DatabaseNotEmptyError
from dataforge.generator.data.orders import build_orders
from dataforge.generator.data.reference import Volumes, build_reference
from dataforge.generator.database.loading import copy_rows, historic_load, is_empty, load_reference

HISTORY = timedelta(days=730)


def fill_db(
    conn: psycopg.Connection,
    rand_gen: random.Random,
    now: datetime,
    order_count: int,
    scale: float = 1.0,
) -> dict[str, int]:
    """Load reference data, then orders and items spread over the last two years.

    Rows keep their generated `updated_at` (triggers are off during the load).
    Returns row counts per table.
    """

    if not is_empty(conn):
        raise DatabaseNotEmptyError(
            "Database is not empty. Recreate it: docker compose down -v && up -d"
        )

    reference = build_reference(rand_gen, Volumes().scaled(scale), before=now - HISTORY)
    scaled_orders = round(order_count * scale)
    orders, items = build_orders(rand_gen, reference.sources, scaled_orders, now - HISTORY, now)
    # Two years of history keep their own updated_at, as an import from an older system would.
    with historic_load(conn):
        load_reference(conn, reference)
        copy_rows(conn, "orders", orders)
        copy_rows(conn, "order_item", [dict(item) for item in items])
    tables = {name: len(rows) for name, rows in reference.tables.items()}
    return tables | {"orders": len(orders), "order_item": len(items)}
