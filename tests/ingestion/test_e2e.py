"""The whole extraction against committed data: fill the source, extract, check what landed."""

import random
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from psycopg import Connection

from dataforge.generator.database.activity import simulate_activity
from dataforge.generator.database.fill import fill_db
from dataforge.ingestion.__main__ import run_extraction
from dataforge.ingestion.watermark import read_watermark

TABLE = "order_item"


@dataclass(frozen=True)
class Extracted:
    """A filled source after its first (full) extraction."""

    reader_conn: Connection
    rand_gen: random.Random
    counts: dict[str, int]
    watermark_file: Path
    landing_dir: Path


@pytest.fixture
def extracted(open_connection, tmp_path, now) -> Extracted:
    """Fill the source with history up to a day ago, commit, and run the first extraction."""
    # The same generator goes on into the activity, so every run produces the same data.
    rand_gen = random.Random(88)
    # A day back: the first watermark lies far outside the lookback, so a second
    # extraction only re-reads what changed after it.
    filled_until = now - timedelta(days=1)
    owner_conn = open_connection("owner")
    counts = fill_db(owner_conn, rand_gen, filled_until, order_count=300, scale=0.1)
    owner_conn.commit()
    watermark_file = tmp_path / "watermark.json"
    landing_dir = tmp_path / "landing"

    reader_conn = open_connection("reader")
    run_extraction(reader_conn, TABLE, filled_until, watermark_file, landing_dir)
    return Extracted(reader_conn, rand_gen, counts, watermark_file, landing_dir)


def test_full_load_lands_every_row(extracted):
    in_postgres, newest = extracted.reader_conn.execute(
        "SELECT count(*), max(updated_at) FROM order_item"
    ).fetchone()
    (landing_file,) = (extracted.landing_dir / TABLE).glob("*.parquet")
    assert in_postgres == extracted.counts[TABLE] > 0
    assert pq.read_table(landing_file).num_rows == in_postgres
    assert read_watermark(extracted.watermark_file, TABLE) == newest


def test_incremental_load_picks_up_new_rows(extracted, open_connection, now):
    app_conn = open_connection("app")
    simulate_activity(app_conn, extracted.rand_gen, now, 20, 5, 0)
    app_conn.commit()
    run_extraction(
        extracted.reader_conn, TABLE, now, extracted.watermark_file, extracted.landing_dir
    )
    in_postgres_count, newest = extracted.reader_conn.execute(
        "SELECT count(*), max(updated_at) FROM order_item"
    ).fetchone()
    (
        _full_load_file,
        after_update_file,
    ) = sorted((extracted.landing_dir / TABLE).glob("*.parquet"))

    pq_table = pq.read_table(extracted.landing_dir / TABLE)
    latest = pq_table.group_by("id").aggregate([("updated_at", "max")])
    landed = {row["id"]: row["updated_at_max"] for row in latest.to_pylist()}
    source = {
        str(id_): updated_at
        for id_, updated_at in extracted.reader_conn.execute(
            "SELECT id, updated_at FROM order_item"
        ).fetchall()
    }
    assert landed == source
    assert read_watermark(extracted.watermark_file, TABLE) == newest
    assert in_postgres_count > pq.read_table(after_update_file).num_rows


def test_late_writes_are_picked_up(extracted, open_connection, now):
    (row_a,), (row_b,) = extracted.reader_conn.execute(
        "SELECT id FROM order_item LIMIT 2"
    ).fetchall()
    # Writer1 updates row A and doesn't commit.
    writer1_conn = open_connection("app")
    writer1_conn.execute(
        "UPDATE order_item SET quantity = quantity + 1 WHERE id = %s",
        (row_a,),
    )
    # Writer2 updates row B and commits.
    writer2_conn = open_connection("app")
    writer2_conn.execute(
        "UPDATE order_item SET quantity = quantity + 1 WHERE id = %s",
        (row_b,),
    )
    writer2_conn.commit()
    # Extract.
    run_extraction(
        extracted.reader_conn, TABLE, now, extracted.watermark_file, extracted.landing_dir
    )
    # Writer1 commits.
    writer1_conn.commit()
    # Extract again with a later extracted_at.
    run_extraction(
        extracted.reader_conn,
        TABLE,
        now + timedelta(hours=1),
        extracted.watermark_file,
        extracted.landing_dir,
    )
    (
        _full_load_file,
        after_update_file,
        after_late_write_file,
    ) = sorted((extracted.landing_dir / TABLE).glob("*.parquet"))

    assert str(row_a) not in pq.read_table(after_update_file).column("id").to_pylist()
    assert str(row_b) in pq.read_table(after_update_file).column("id").to_pylist()
    assert str(row_a) in pq.read_table(after_late_write_file).column("id").to_pylist()


# TODO: test_deleted_rows_are_detected after reconciliation step
