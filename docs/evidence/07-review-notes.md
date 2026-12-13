# Security and reliability review

Reviewed the current backend, frontend login path, tests, and the change from merge base `7068218ac613ed2a3eb529c4e0bc417bfe0db985`. The review included staged, unstaged, and untracked files. No staged changes were present when the review began.

## Confirmed bugs fixed

1. **Validation response exposed submitted passwords.** `backend/main.py` removed the rejected `input` only for upload and chat validation errors. An overlong password sent to `/api/v1/auth/login` appeared verbatim in the 422 response. The handler now removes `input` from every validation error. Regression: `backend/tests/test_security_reliability.py::test_login_validation_does_not_echo_rejected_password`.
2. **Concurrent submission retries could fail with a server error.** `backend/app/services/incidents.py::create_incident` checked `request_id` before starting its transaction. A second writer could claim that key before the insert, causing a unique-constraint error. After a failed transaction, the service now checks for a committed row with that request ID: it returns the existing incident for the same creator or raises `Conflict` for a different creator. Other errors still propagate. Two in-memory regression tests simulate this race.

Before the fixes, all three new regression tests failed with the expected password echo or `sqlite3.IntegrityError`. After the fixes, `backend/.venv/Scripts/python.exe -m pytest tests -q` reported **11 passed in 2.47s**.

## Other checks and remaining risk

- **SQL injection:** No confirmed injection path. Reviewed service queries use bound values; dynamic admin table names are checked against a fixed allowlist, and column names come from schema introspection and are quoted.
- **Input validation and status transitions:** Typed API bodies and service checks reject invalid core workflow inputs. Claim, update, and RCA closure guard the incident version and state; completed incidents cannot be updated or closed again. No additional unguarded transition was confirmed.
- **Secrets:** No tracked `.env` or `.db` file was found. `backend/app/db/seed_users.py` provisions demo accounts, including an admin, with the publicly known `welcome@1` password, and `frontend/src/components/LoginScreen.tsx` contains a one-click login using it. The README explicitly documents this as PoC behavior. **Do not expose these seeded accounts on a public deployment.** Existing deployed demo accounts would require credential rotation; this review did not connect to Turso or change the documented demo login flow.
- **Test isolation:** `backend/tests/conftest.py` clears both Turso environment variables and constructs the database with `sqlite3.connect(":memory:")`. The new tests use only that fixture. No test using a real database file or Turso was found or run.

The retry regression simulates the database uniqueness collision with an in-memory SQLite connection; remote Turso concurrency was not exercised under the repository's test rule.
