"""Authenticate existing active users and issue an expiring session token."""

import os
from datetime import datetime, timedelta, timezone

import jwt

from .passwords import hash_password, verify_password


# Unknown users still perform the password verification work.
_DUMMY_HASH = hash_password("unused-placeholder")


def login(connection, username: str, password: str):
    secret = os.getenv("AUTH_JWT_SECRET", "").strip()
    if not secret:
        raise RuntimeError("Login is not configured")
    username = username.strip()
    user = connection.execute(
        "SELECT id,display_name,email,role,is_active,password_hash FROM users "
        "WHERE id=? OR email=? COLLATE NOCASE LIMIT 1", (username, username),
    ).fetchone()
    stored_hash = user[5] if user and user[5] else _DUMMY_HASH
    valid = verify_password(password, stored_hash)
    if not valid or not user or not user[4] or not user[5]:
        raise PermissionError("Invalid username or password")
    now = datetime.now(timezone.utc)
    token = jwt.encode({"sub": user[0], "iat": now, "exp": now + timedelta(hours=8)}, secret, algorithm="HS256")
    return {
        "access_token": token, "token_type": "bearer",
        "user": dict(zip(("id", "display_name", "email", "role"), user[:4])),
    }
