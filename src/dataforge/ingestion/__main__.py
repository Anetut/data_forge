"""Command line: `python -m dataforge.ingestion`."""

from datetime import UTC, datetime
from pathlib import Path

from psycopg import Connection

from dataforge.db import connect
from dataforge.ingestion.extract import extract_changes, extract_schema
from dataforge.ingestion.landing import write_landing_file
from dataforge.ingestion.watermark import read_watermark, save_watermark
from dataforge.paths import LANDING_DIR, WATERMARK_FILE


def main() -> None:
    # The extraction only reads: it can't change the source, even by mistake.
    with connect(role="reader") as conn:
        table_name = "order_item"
        extracted_at = datetime.now(UTC)
        run_extraction(conn, table_name, extracted_at, WATERMARK_FILE, LANDING_DIR)


def run_extraction(
    conn: Connection,
    table_name: str,
    extracted_at: datetime,
    watermark_file: Path,
    landing_dir: Path,
) -> None:
    # Extract changes since the last watermark, write to a landing file, and update the watermark.

    batch_id = extracted_at.strftime("%Y%m%dT%H%M%SZ")
    watermark = read_watermark(watermark_file, table_name)
    rows = extract_changes(conn, table_name, watermark)
    if len(rows) != 0:
        schema = extract_schema(conn, table_name)
        write_landing_file(landing_dir, table_name, batch_id, extracted_at, rows, schema)
        newest_row = max(row["updated_at"] for row in rows)
        last_updated = max(newest_row, watermark) if watermark is not None else newest_row
        save_watermark(watermark_file, table_name, last_updated)


if __name__ == "__main__":
    main()
