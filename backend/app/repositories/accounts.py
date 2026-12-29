"""Accounts belong to Supabase Auth, which keeps them in auth.users of the same
database. The API connects as a role that may delete from it, so account
deletion needs no Supabase service key on the server."""

from __future__ import annotations

from typing import Any

from psycopg.errors import UndefinedTable

from app.db import connection

# Any constant works; it only has to be the same for every caller. Taken by
# everything that starts a run or removes an account, so the two cannot overlap.
_ACCOUNT_LOCK = 7_310_001

# Replaces the user id on a deleted account's run_starts rows. The rows must
# stay until they expire: they count toward the total daily limit, and a user
# could otherwise sign up, spend, delete the account and repeat.
_DELETED_USER = "deleted"


class AccountsUnavailable(Exception):
    """This database has no Supabase Auth tables, as in CI and local Postgres."""


class SessionsHidden(Exception):
    """Row level security hides auth.sessions from this database role."""


def session_is_live(session_id: str | None) -> bool:
    """True while Supabase keeps this session. It deletes the row when the user
    signs out, changes the password on another device, or deletes the account.

    One query on the primary key, because every signed-in request makes it.
    """
    try:
        with connection() as conn:
            row = conn.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM auth.sessions
                    WHERE id = %s::uuid AND (not_after IS NULL OR not_after > now())
                ) AS live, row_security_active('auth.sessions') AS hidden
                """,
                (session_id,),
            ).fetchone()
    except UndefinedTable:
        # No Supabase Auth in this database, as in CI and local Postgres.
        return True
    if row["hidden"]:
        # Without this, every session would look ended and the log would not say why.
        raise SessionsHidden
    return row["live"]


def lock_accounts(conn: Any) -> None:
    """Held until the transaction ends."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (_ACCOUNT_LOCK,))


def _has_auth_users(conn: Any) -> bool:
    return conn.execute("SELECT to_regclass('auth.users') AS t").fetchone()["t"] is not None


def account_is_gone(conn: Any, user_id: str) -> bool:
    """True when Supabase no longer knows this user. The session check at the start
    of a request does not hold the account lock, so a deletion can come after it."""
    if not _has_auth_users(conn):
        return False
    row = conn.execute("SELECT 1 FROM auth.users WHERE id = %s::uuid", (user_id,)).fetchone()
    return row is None


def delete_account(user_id: str) -> list[str]:
    """Remove the sign-in account, every decision and every event, or nothing.

    Returns the ids of the decisions, so the caller can stop the ones in
    progress. Supabase's own tables and `profiles` cascade from auth.users.
    """
    with connection() as conn:
        lock_accounts(conn)
        if not _has_auth_users(conn):
            raise AccountsUnavailable
        rows = conn.execute(
            "DELETE FROM decisions WHERE user_id = %s RETURNING id", (user_id,)
        ).fetchall()
        conn.execute(
            "UPDATE run_starts SET user_id = %s WHERE user_id = %s", (_DELETED_USER, user_id)
        )
        conn.execute("DELETE FROM auth.users WHERE id = %s::uuid", (user_id,))
    return [row["id"] for row in rows]
