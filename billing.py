"""Provider-neutral subscription lifecycle for Rachel Auto-Post.

Payment providers can confirm a recurring charge more than once.  This module
records every provider event idempotently, then creates exactly one entitlement
cycle for a paid period.  It contains no plan price or quota policy: the
checkout layer supplies those only after the commercial plan is final.
"""
import json
import time

VALID_STATUSES = {"active", "grace", "suspended", "cancelled"}


def _json(value):
    return json.dumps(value or {}, ensure_ascii=False, separators=(",", ":"))


def create_subscription(conn, *, account_id, plan_id, provider, provider_subscription_id,
                        starts_at, ends_at, metadata=None, at=None):
    """Create a local subscription after the provider enrolment succeeded."""
    if not all((account_id, plan_id, provider, provider_subscription_id)):
        raise ValueError("subscription identity incomplete")
    starts_at, ends_at = float(starts_at), float(ends_at)
    if ends_at <= starts_at:
        raise ValueError("invalid subscription period")
    at = time.time() if at is None else float(at)
    existing = conn.execute(
        "SELECT * FROM subscriptions WHERE provider=? AND provider_subscription_id=?",
        (provider, provider_subscription_id),
    ).fetchone()
    if existing:
        if existing["account_id"] != account_id or existing["plan_id"] != plan_id:
            raise ValueError("provider subscription already belongs to another account or plan")
        return dict(existing)
    sub_id = "sub-" + provider_subscription_id
    conn.execute(
        """INSERT INTO subscriptions(id,account_id,plan_id,status,provider,provider_subscription_id,
           current_period_start,current_period_end,metadata,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (sub_id, account_id, plan_id, "suspended", provider, provider_subscription_id,
         starts_at, ends_at, _json(metadata), at, at),
    )
    return dict(conn.execute("SELECT * FROM subscriptions WHERE id=?", (sub_id,)).fetchone())


def apply_paid_cycle(conn, *, provider, event_id, provider_subscription_id, starts_at,
                     ends_at, quotas, raw=None, at=None):
    """Idempotently activate a paid cycle and return whether it was newly applied."""
    if not event_id:
        raise ValueError("missing provider event id")
    starts_at, ends_at = float(starts_at), float(ends_at)
    if ends_at <= starts_at:
        raise ValueError("invalid subscription period")
    if not isinstance(quotas, dict) or any(int(v or 0) < 0 for v in quotas.values()):
        raise ValueError("invalid quotas")
    at = time.time() if at is None else float(at)
    conn.execute("BEGIN IMMEDIATE")
    try:
        seen = conn.execute(
            "SELECT id FROM subscription_events WHERE provider=? AND event_id=?", (provider, event_id)
        ).fetchone()
        if seen:
            conn.execute("ROLLBACK")
            return {"applied": False, "reason": "duplicate_event"}
        sub = conn.execute(
            "SELECT * FROM subscriptions WHERE provider=? AND provider_subscription_id=?",
            (provider, provider_subscription_id),
        ).fetchone()
        if not sub:
            conn.execute("ROLLBACK")
            return {"applied": False, "reason": "unknown_subscription"}
        conn.execute(
            "INSERT INTO subscription_events(subscription_id,provider,event_id,event_type,status,raw,created_at) VALUES(?,?,?,?,?,?,?)",
            (sub["id"], provider, event_id, "cycle_paid", "active", _json(raw), at),
        )
        conn.execute(
            """UPDATE subscriptions SET status='active', current_period_start=?, current_period_end=?,
               updated_at=? WHERE id=?""",
            (starts_at, ends_at, at, sub["id"]),
        )
        conn.execute(
            """INSERT OR IGNORE INTO subscription_cycles(id,subscription_id,starts_at,ends_at,quotas,usage,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            ("cycle-" + sub["id"] + "-" + str(int(starts_at)), sub["id"], starts_at, ends_at,
             _json(quotas), "{}", at, at),
        )
        conn.execute("COMMIT")
        return {"applied": True, "subscription_id": sub["id"]}
    except Exception:
        conn.execute("ROLLBACK")
        raise


def set_status(conn, *, provider, event_id, provider_subscription_id, status, raw=None, at=None):
    """Record a non-charge subscription event such as a cancellation or suspension."""
    if status not in VALID_STATUSES:
        raise ValueError("invalid subscription status")
    if not event_id:
        raise ValueError("missing provider event id")
    at = time.time() if at is None else float(at)
    conn.execute("BEGIN IMMEDIATE")
    try:
        if conn.execute("SELECT 1 FROM subscription_events WHERE provider=? AND event_id=?", (provider, event_id)).fetchone():
            conn.execute("ROLLBACK")
            return {"applied": False, "reason": "duplicate_event"}
        sub = conn.execute("SELECT * FROM subscriptions WHERE provider=? AND provider_subscription_id=?", (provider, provider_subscription_id)).fetchone()
        if not sub:
            conn.execute("ROLLBACK")
            return {"applied": False, "reason": "unknown_subscription"}
        conn.execute("INSERT INTO subscription_events(subscription_id,provider,event_id,event_type,status,raw,created_at) VALUES(?,?,?,?,?,?,?)",
                     (sub["id"], provider, event_id, "status", status, _json(raw), at))
        conn.execute("UPDATE subscriptions SET status=?, updated_at=? WHERE id=?", (status, at, sub["id"]))
        conn.execute("COMMIT")
        return {"applied": True, "subscription_id": sub["id"], "status": status}
    except Exception:
        conn.execute("ROLLBACK")
        raise
