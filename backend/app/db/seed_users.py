"""Run explicitly with python -m app.db.seed_users to provision demo accounts."""

from datetime import datetime, timezone

from app.auth.passwords import hash_password
from .connection import connect, initialize_schema


DEMO_USERS = (
    ("aarav.mehta", "Aarav Mehta", "admin"),
    ("maya.rao", "Maya Rao", "member"),
    ("noah.bennett", "Noah Bennett", "member"),
    ("priya.shah", "Priya Shah", "member"),
    ("ethan.brooks", "Ethan Brooks", "member"),
    ("zoe.turner", "Zoe Turner", "member"),
    ("liam.carter", "Liam Carter", "member"),
    ("nora.patel", "Nora Patel", "member"),
    ("oliver.reed", "Oliver Reed", "member"),
    ("aisha.khan", "Aisha Khan", "member"),
)

# Identifiers are fixed application schema names; all account values use parameters.
USER_REFERENCES = (
    ("knowledge_document_requests", "user_id"),
    ("incidents", "created_by"), ("incidents", "owner_user_id"),
    ("incident_team", "user_id"), ("incident_rcas", "submitted_by"),
    ("rca_supporters", "user_id"), ("incident_events", "actor_user_id"),
    ("incident_updates_log", "actor_user_id"),
    ("knowledge_documents", "submitted_by"),
    ("knowledge_documents", "created_by"), ("knowledge_documents", "updated_by"),
)


def seed_demo_users(connection):
    created, replaced = 0, 0
    created_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    try:
        connection.execute("BEGIN")
        for number, (user_id, display_name, role) in enumerate(DEMO_USERS, start=1):
            old_id = f"dummy{number}"
            email = f"{user_id}@handoverdesk.test"
            legacy = connection.execute("SELECT email FROM users WHERE id=?", (old_id,)).fetchone()
            if legacy and legacy[0].lower() != f"{old_id}@handoverdesk.test":
                raise ValueError(f"Refusing to replace an unrelated account using ID {old_id}")
            existing = connection.execute("SELECT id,display_name,email FROM users WHERE id=? OR email=?", (user_id, email)).fetchone()
            if existing:
                if tuple(existing) != (user_id, display_name, email) or legacy:
                    raise ValueError(f"Demo account collision for {user_id}; no accounts were changed")
            else:
                connection.execute(
                    "INSERT INTO users(id,display_name,email,role,is_active,created_at,password_hash) "
                    "VALUES(?,?,?,?,1,?,?)",
                    (user_id, display_name, email, role, created_at, hash_password("welcome@1")),
                )
                created += 1
            if legacy:
                for table, column in USER_REFERENCES:
                    connection.execute(f'UPDATE "{table}" SET "{column}"=? WHERE "{column}"=?', (user_id, old_id))
                connection.execute("DELETE FROM users WHERE id=?", (old_id,))
                replaced += 1
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Demo account replacement would leave invalid user references")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return {"created": created, "replaced": replaced}


def main():
    connection = connect()
    try:
        initialize_schema(connection)
        result = seed_demo_users(connection)
    finally:
        connection.close()
    print(f"Created {result['created']} named demo accounts; replaced {result['replaced']} legacy dummy accounts in Turso.")
    print("Demo admin: Aarav Mehta (aarav.mehta). Demo user: Maya Rao (maya.rao).")


if __name__ == "__main__":
    main()
