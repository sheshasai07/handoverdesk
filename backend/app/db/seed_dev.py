"""Legacy identity-only seed; use app.db.seed_users for password-enabled accounts.

Run from backend/ with: python -m app.db.seed_dev
"""

import os
from datetime import datetime, timezone

from .connection import connect, initialize_schema


LOCAL_ADMIN_ID = "local-admin"


def seed_local_admin(connection):
    existing = connection.execute(
        "SELECT role, is_active FROM users WHERE id=?", (LOCAL_ADMIN_ID,)
    ).fetchone()
    if existing is not None:
        if existing != ("admin", 1):
            raise ValueError("local-admin already exists but is not an active admin")
        return

    created_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    connection.execute(
        "INSERT INTO users(id, display_name, email, role, is_active, created_at) "
        "VALUES(?, ?, ?, 'admin', 1, ?)",
        (LOCAL_ADMIN_ID, "Local Admin", "local-admin@handoverdesk.invalid", created_at),
    )
    connection.commit()


def main():
    if os.getenv("APP_ENV") != "development":
        raise ValueError("Set APP_ENV=development before seeding a development account")

    connection = connect()
    try:
        initialize_schema(connection)
        seed_local_admin(connection)
    finally:
        connection.close()
    print(f"Legacy identity {LOCAL_ADMIN_ID} is in Turso. Use app.db.seed_users for password-enabled demo accounts.")


if __name__ == "__main__":
    main()
