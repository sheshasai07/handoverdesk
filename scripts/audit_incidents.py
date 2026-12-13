"""Read-only incident audit. Run from the repo root: python scripts/audit_incidents.py.

Uses the configured Turso connection. --stale-days defaults to 7; findings exit 1.
"""

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


def audit_incidents(connection, *, stale_days=7, as_of=None):
    """Return open incidents inactive past the cutoff and completed ones lacking RCA."""
    if isinstance(stale_days, bool) or not isinstance(stale_days, int) or stale_days < 1:
        raise ValueError("stale_days must be a positive integer")
    as_of = as_of or datetime.now(timezone.utc)
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must include a timezone")
    cutoff = (as_of.astimezone(timezone.utc) - timedelta(days=stale_days)).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")

    stale_open = connection.execute(
        "SELECT incident_number,updated_at FROM incidents "
        "WHERE status='open' AND updated_at < ? ORDER BY updated_at,incident_number",
        (cutoff,),
    ).fetchall()
    completed_without_rca = connection.execute(
        "SELECT i.incident_number,i.completed_at FROM incidents i "
        "LEFT JOIN incident_rcas r ON r.incident_id=i.id "
        "WHERE i.status='completed' AND r.incident_id IS NULL "
        "ORDER BY i.completed_at,i.incident_number"
    ).fetchall()
    return {
        "stale_open": [
            {"incident_number": number, "updated_at": updated_at}
            for number, updated_at in stale_open
        ],
        "completed_without_rca": [
            {"incident_number": number, "completed_at": completed_at}
            for number, completed_at in completed_without_rca
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Audit stale open incidents and missing RCA records")
    parser.add_argument("--stale-days", type=int, default=7, help="Days without updates (default: 7)")
    args = parser.parse_args(argv)
    if args.stale_days < 1:
        parser.error("--stale-days must be a positive integer")

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.db.connection import connect

    connection = connect()
    try:
        report = audit_incidents(connection, stale_days=args.stale_days)
    finally:
        connection.close()
    print(json.dumps(report, indent=2))
    return 1 if any(report.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
