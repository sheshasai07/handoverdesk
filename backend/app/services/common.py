import json
import re
from contextlib import contextmanager
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def row(cursor):
    value = cursor.fetchone()
    return dict(zip((field[0] for field in cursor.description), value)) if value is not None else None


def rows(cursor):
    fields = [field[0] for field in cursor.description]
    return [dict(zip(fields, value)) for value in cursor.fetchall()]


def dumps(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def require_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required")
    return value.strip()


def require_range(start, end):
    for value in (start, end):
        require_timestamp(value)
    if start >= end:
        raise ValueError("Date range is inverted")


def require_timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", value):
        raise ValueError("Dates must be UTC ISO timestamps with milliseconds")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError as exc:
        raise ValueError("Invalid UTC timestamp") from exc


@contextmanager
def transaction(connection):
    connection.execute("BEGIN")
    try:
        yield
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def actor(connection, user_id, admin=False):
    cache = getattr(connection, "actor_cache", None)
    user = cache.get(user_id) if cache is not None else None
    if user is None:
        user = row(connection.execute("SELECT id,role FROM users WHERE id=? AND is_active=1", (user_id,)))
        if user is not None and cache is not None:
            cache[user_id] = user
    if user is None:
        raise PermissionError("Authenticated active user required")
    if admin and user["role"] != "admin":
        raise PermissionError("Admin role required")
    return user


def active_users(connection, user_ids):
    user_ids = set(user_ids)
    if not user_ids:
        raise ValueError("At least one active user is required")
    for user_id in user_ids:
        actor(connection, user_id)
    return sorted(user_ids)


def departments(connection, codes):
    codes = set(codes)
    if not codes:
        raise ValueError("At least one department is required")
    for code in codes:
        if row(connection.execute("SELECT code FROM departments WHERE code=? AND is_active=1", (code,))) is None:
            raise ValueError(f"Unknown or inactive department: {code}")
    return sorted(codes)
