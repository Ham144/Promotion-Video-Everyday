"""Passwordless account authentication for Rachel subscriptions."""
import hashlib
import hmac
import secrets
import time

OTP_TTL_SECONDS = 10 * 60
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60
MAX_ATTEMPTS = 5


def _hash(secret, value):
    return hashlib.sha256(secret + b":" + value.encode()).hexdigest()


def issue_otp(conn, secret, email, now=None, code=None, new_id=None):
    now = time.time() if now is None else float(now)
    new_id = new_id or (lambda: secrets.token_urlsafe(16))
    code = code or ("%06d" % secrets.randbelow(1_000_000))
    conn.execute(
        "UPDATE login_otps SET consumed_at=? WHERE email=? AND consumed_at IS NULL",
        (now, email),
    )
    otp_id = new_id()
    conn.execute(
        "INSERT INTO login_otps(id,email,code_hash,expires_at,created_at) VALUES(?,?,?,?,?)",
        (otp_id, email, _hash(secret, code), now + OTP_TTL_SECONDS, now),
    )
    return {"id": otp_id, "code": code, "expires_at": now + OTP_TTL_SECONDS}


def verify_otp(conn, secret, email, code, now=None, new_id=None, new_token=None):
    now = time.time() if now is None else float(now)
    new_id = new_id or (lambda: secrets.token_urlsafe(16))
    new_token = new_token or (lambda: secrets.token_urlsafe(32))
    row = conn.execute(
        "SELECT * FROM login_otps WHERE email=? AND consumed_at IS NULL ORDER BY created_at DESC LIMIT 1",
        (email,),
    ).fetchone()
    if not row or row["expires_at"] <= now:
        return {"ok": False, "reason": "expired_or_missing"}
    if row["attempts"] >= MAX_ATTEMPTS:
        return {"ok": False, "reason": "too_many_attempts"}
    if not hmac.compare_digest(row["code_hash"], _hash(secret, str(code).strip())):
        conn.execute("UPDATE login_otps SET attempts=attempts+1 WHERE id=?", (row["id"],))
        return {"ok": False, "reason": "invalid_code"}

    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("UPDATE login_otps SET consumed_at=? WHERE id=? AND consumed_at IS NULL", (now, row["id"]))
        account = conn.execute("SELECT id FROM accounts WHERE email=?", (email,)).fetchone()
        account_id = account["id"] if account else new_id()
        if account:
            conn.execute("UPDATE accounts SET updated_at=? WHERE id=?", (now, account_id))
        else:
            conn.execute("INSERT INTO accounts(id,email,created_at,updated_at) VALUES(?,?,?,?)", (account_id, email, now, now))
        conn.execute("UPDATE customers SET account_id=? WHERE email=?", (account_id, email))
        token = new_token()
        conn.execute(
            "INSERT INTO sessions(id,account_id,token_hash,expires_at,created_at) VALUES(?,?,?,?,?)",
            (new_id(), account_id, _hash(secret, token), now + SESSION_TTL_SECONDS, now),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"ok": True, "account_id": account_id, "token": token, "expires_at": now + SESSION_TTL_SECONDS}


def account_for_token(conn, secret, token, now=None):
    if not token:
        return None
    now = time.time() if now is None else float(now)
    return conn.execute(
        """SELECT a.id, a.email FROM sessions s JOIN accounts a ON a.id=s.account_id
           WHERE s.token_hash=? AND s.expires_at>? AND s.revoked_at IS NULL""",
        (_hash(secret, token), now),
    ).fetchone()


def revoke_token(conn, secret, token, now=None):
    if not token:
        return
    now = time.time() if now is None else float(now)
    conn.execute("UPDATE sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL", (now, _hash(secret, token)))
