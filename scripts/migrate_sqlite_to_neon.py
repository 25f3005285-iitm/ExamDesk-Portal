
"""Copy ExamDesk data from local SQLite into an empty PostgreSQL database."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import MetaData, create_engine, func, select, text

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DB = Path(
    os.getenv("SOURCE_SQLITE_DB", ROOT / "instance" / "examdesk.db")
)


def main() -> int:
    if not SOURCE_DB.is_file():
        print(f"Source SQLite database not found: {SOURCE_DB}", file=sys.stderr)
        return 1

    if not os.getenv("DATABASE_URL"):
        print("DATABASE_URL is not set.", file=sys.stderr)
        return 1

    from app import create_app
    from app.extensions import db
    from config import Config

    source_engine = create_engine(
        f"sqlite:///{SOURCE_DB.as_posix()}"
    )

    try:
        app = create_app(Config)

        # All Flask-SQLAlchemy operations must run inside this context.
        with app.app_context():
            target_engine = db.engine

            if target_engine.dialect.name != "postgresql":
                print(
                    "DATABASE_URL must point to PostgreSQL/Neon.",
                    file=sys.stderr,
                )
                return 1

            metadata = db.metadata
            tables = list(metadata.sorted_tables)

            source_metadata = MetaData()
            source_metadata.reflect(bind=source_engine)

            # Check that the target contains no existing records.
            with target_engine.connect() as conn:
                existing = {
                    table.name: conn.execute(
                        select(func.count()).select_from(table)
                    ).scalar_one()
                    for table in tables
                }

            non_empty = {
                name: count
                for name, count in existing.items()
                if count
            }

            if non_empty:
                print(
                    f"Target database is not empty: {non_empty}",
                    file=sys.stderr,
                )
                return 1

            source_counts = {}

            # Copy all records in one transaction.
            with (
                source_engine.connect() as source_conn,
                target_engine.begin() as target_conn,
            ):
                for table in tables:
                    source_table = source_metadata.tables.get(table.name)

                    if source_table is None:
                        raise RuntimeError(
                            f"Source database is missing table: {table.name}"
                        )

                    rows = source_conn.execute(
                        select(source_table)
                    ).mappings().all()

                    source_counts[table.name] = len(rows)

                    if rows:
                        target_conn.execute(
                            table.insert(),
                            [dict(row) for row in rows],
                        )

                # Advance PostgreSQL sequences for copied integer IDs.
                for table in tables:
                    if len(table.primary_key.columns) != 1:
                        continue

                    pk = next(iter(table.primary_key.columns))

                    if pk.name != "id":
                        continue

                    sequence = target_conn.execute(
                        text(
                            "SELECT pg_get_serial_sequence(:table_name, :column_name)"
                        ),
                        {
                            "table_name": table.name,
                            "column_name": "id",
                        },
                    ).scalar_one_or_none()

                    if sequence:
                        max_id = target_conn.execute(
                            select(func.max(pk))
                        ).scalar_one()

                        if max_id is not None:
                            target_conn.execute(
                                text(
                                    "SELECT setval(CAST(:sequence_name AS regclass), :value, true)"
                                ),
                                {
                                    "sequence_name": sequence,
                                    "value": max_id,
                                },
                            )

            # Verify the copied records.
            with target_engine.connect() as conn:
                target_counts = {
                    table.name: conn.execute(
                        select(func.count()).select_from(table)
                    ).scalar_one()
                    for table in tables
                }

            if source_counts != target_counts:
                raise RuntimeError(
                    "Row-count verification failed.\n"
                    f"Source: {source_counts}\n"
                    f"Target: {target_counts}"
                )

            print("\nMigration completed and verified!")

            for name, count in source_counts.items():
                print(f"{name}: {count} rows")

            print("\nOriginal SQLite database was not modified.")
            return 0

    finally:
        source_engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
