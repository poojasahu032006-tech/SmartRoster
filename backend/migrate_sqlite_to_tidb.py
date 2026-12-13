
import argparse
import json
import os
import sqlite3
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from sqlalchemy import MetaData, URL, create_engine, select, func
from sqlalchemy.types import Date, DateTime, Time, Numeric, Boolean, JSON


TABLE_COUNTS = {
    "pods": 4,
    "employees": 36,
    "brands": 25,
    "brand_processes": 75,
    "employee_process_assignments": 170,
    "public_holidays": 1,
    "employee_time_off": 0,
    "rosters": 9,
    "roster_process_snapshots": 675,
    "roster_employee_snapshots": 324,
    "roster_assignment_snapshots": 1423,
    "roster_process_days": 20925,
    "roster_employee_days": 10044,
    "roster_allocations": 17190,
    "roster_conflicts": 310,
    "users": 5,
}

TABLES = list(TABLE_COUNTS.keys())
BATCH_SIZE = 500


def convert_value(value, column_type):
    if value is None:
        return None

    if isinstance(column_type, JSON):
        return json.loads(value) if isinstance(value, str) else value
    if isinstance(column_type, DateTime):
        return value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if isinstance(column_type, Date):
        return value if isinstance(value, date) else date.fromisoformat(value)
    if isinstance(column_type, Time):
        return value if isinstance(value, time) else time.fromisoformat(value)
    if isinstance(column_type, Numeric):
        return Decimal(str(value))
    if isinstance(column_type, Boolean):
        return bool(value)

    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually transfer data to TiDB. Default is dry-run.",
    )
    args = parser.parse_args()

    print("\nSMARTROSTER SQLITE -> TIDB MIGRATION")
    print("Mode:", "ACTUAL MIGRATION" if args.execute else "DRY RUN ONLY")

    db_path = Path("backend/instance/smartroster_demo.db")
    ca_file = Path("backend/certs/tidb-ca.pem").resolve()

    if not db_path.exists():
        raise RuntimeError("Local SQLite database not found.")

    if not ca_file.exists():
        raise RuntimeError("TiDB CA certificate not found.")

    username = os.environ.get("TIDB_USERNAME")
    password = os.environ.get("TIDB_PASSWORD")

    if not username or not password:
        raise RuntimeError(
            "TIDB_USERNAME or TIDB_PASSWORD missing. "
            "Set both environment variables before running."
        )

    source = sqlite3.connect(
        "file:backend/instance/smartroster_demo.db?mode=ro",
        uri=True,
    )
    source.row_factory = sqlite3.Row

    url = URL.create(
        "mysql+pymysql",
        username=username,
        password=password,
        host="gateway01.ap-northeast-1.prod.aws.tidbcloud.com",
        port=4000,
        database="smartroster_db",
    )

    engine = create_engine(
        url,
        connect_args={
            "ssl": {"ca": str(ca_file)},
            "ssl_verify_cert": True,
            "ssl_verify_identity": True,
        },
    )

    try:
        metadata = MetaData()
        metadata.reflect(bind=engine, only=TABLES)

        if set(metadata.tables.keys()) != set(TABLES):
            raise RuntimeError("TiDB table list does not match expected tables.")

        print("\nChecking source and destination...")

        source_counts = {}

        for name, expected in TABLE_COUNTS.items():
            actual = source.execute(
                f'SELECT COUNT(*) FROM "{name}"'
            ).fetchone()[0]
            source_counts[name] = actual

            if actual != expected:
                raise RuntimeError(
                    f"Source count mismatch in {name}: "
                    f"expected {expected}, found {actual}"
                )

            source_columns = {
                row[1]
                for row in source.execute(
                    f'PRAGMA table_info("{name}")'
                ).fetchall()
            }
            target_columns = set(metadata.tables[name].c.keys())

            if source_columns != target_columns:
                raise RuntimeError(
                    f"Column mismatch in {name}. "
                    f"Source-only: {source_columns - target_columns}; "
                    f"TiDB-only: {target_columns - source_columns}"
                )

        with engine.connect() as connection:
            destination_counts = {
                name: connection.execute(
                    select(func.count()).select_from(metadata.tables[name])
                ).scalar_one()
                for name in TABLES
            }

        print("\nTable                 Local       TiDB")
        print("-" * 43)

        for name in TABLES:
            print(
                f"{name:30} {source_counts[name]:>6} "
                f"{destination_counts[name]:>10}"
            )

        if any(destination_counts.values()):
            raise RuntimeError(
                "TiDB is not empty. No migration performed."
            )

        print("\nAll 16 tables and columns match.")
        print("Local record total:", sum(source_counts.values()))
        print("TiDB is empty and ready.")

        if not args.execute:
            print("\nDRY RUN COMPLETE — NO DATA WAS WRITTEN.")
            print("Actual transfer requires the --execute option.")
            return

        print("\nStarting actual data transfer...")

        deferred_pod_leads = []
        deferred_roster_parents = []

        with engine.begin() as connection:
            for name in TABLES:
                table = metadata.tables[name]
                rows = source.execute(
                    f'SELECT * FROM "{name}" ORDER BY id'
                ).fetchall()

                print(f"Transferring {name}: {len(rows)} records")

                prepared = []

                for source_row in rows:
                    row = dict(source_row)

                    if name == "pods" and row.get("pod_lead_id") is not None:
                        deferred_pod_leads.append(
                            (row["id"], row["pod_lead_id"])
                        )
                        row["pod_lead_id"] = None

                    if name == "rosters" and row.get("parent_roster_id") is not None:
                        deferred_roster_parents.append(
                            (row["id"], row["parent_roster_id"])
                        )
                        row["parent_roster_id"] = None

                    converted = {
                        column.name: convert_value(
                            row[column.name], column.type
                        )
                        for column in table.columns
                    }
                    prepared.append(converted)

                for start in range(0, len(prepared), BATCH_SIZE):
                    batch = prepared[start:start + BATCH_SIZE]
                    if batch:
                        connection.execute(table.insert(), batch)

            pods = metadata.tables["pods"]

            for pod_id, lead_id in deferred_pod_leads:
                connection.execute(
                    pods.update()
                    .where(pods.c.id == pod_id)
                    .values(pod_lead_id=lead_id)
                )

            rosters = metadata.tables["rosters"]

            for roster_id, parent_id in deferred_roster_parents:
                connection.execute(
                    rosters.update()
                    .where(rosters.c.id == roster_id)
                    .values(parent_roster_id=parent_id)
                )

            print("\nVerifying transferred records...")

            for name, expected in TABLE_COUNTS.items():
                table = metadata.tables[name]
                actual = connection.execute(
                    select(func.count()).select_from(table)
                ).scalar_one()

                if actual != expected:
                    raise RuntimeError(
                        f"Verification failed for {name}: "
                        f"expected {expected}, found {actual}"
                    )

        print("\nMIGRATION SUCCESSFUL!")
        print("All 16 table counts verified.")
        print("Total records transferred:", sum(TABLE_COUNTS.values()))

    finally:
        source.close()
        engine.dispose()


if __name__ == "__main__":
    main()
