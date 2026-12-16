"""Subscription entitlement and quota rules for Rachel Auto-Post.

The module only depends on a SQLite connection so billing, the scheduler and
the dashboard all evaluate the same rule. It deliberately does not decide plan
prices or quotas; those are created when a billing period starts.
"""
import json
import time

ACTIVE_STATUSES = {"active", "grace"}
VALID_KINDS = {"poster", "carousel", "short"}


def _load(value, fallback):
    try:
        result = json.loads(value or "")
        return result if isinstance(result, dict) else fallback
    except (TypeError, ValueError):
        return fallback


def current_cycle(conn, account_id, at=None):
    """Return the account's live subscription and its current entitlement cycle."""
    at = time.time() if at is None else float(at)
    row = conn.execute(
        """
        SELECT s.id AS subscription_id, s.plan_id, s.status, s.current_period_end,
               c.id AS cycle_id, c.starts_at, c.ends_at, c.quotas, c.usage
        FROM subscriptions s
        JOIN subscription_cycles c ON c.subscription_id = s.id
        WHERE s.account_id=?
          AND s.status IN ('active', 'grace')
          AND s.current_period_end>?
          AND c.starts_at<=? AND c.ends_at>?
        ORDER BY s.current_period_end DESC, c.ends_at DESC
        LIMIT 1
        """,
        (account_id, at, at, at),
    ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["quotas"] = _load(item["quotas"], {})
    item["usage"] = _load(item["usage"], {})
    return item


def allowance(conn, account_id, kind, at=None):
    """Return whether one item of `kind` can be generated, with quota detail."""
    if kind not in VALID_KINDS:
        return {"ok": False, "reason": "unknown_kind"}
    cycle = current_cycle(conn, account_id, at)
    if not cycle:
        return {"ok": False, "reason": "no_active_entitlement"}
    limit = max(0, int(cycle["quotas"].get(kind, 0) or 0))
    used = max(0, int(cycle["usage"].get(kind, 0) or 0))
    return {
        "ok": used < limit,
        "reason": "ok" if used < limit else "quota_exhausted",
        "subscription_id": cycle["subscription_id"],
        "cycle_id": cycle["cycle_id"],
        "kind": kind,
        "used": used,
        "limit": limit,
        "remaining": max(0, limit - used),
    }


def consume(conn, account_id, kind, at=None):
    """Atomically reserve one quota unit before a scheduler creates content."""
    result = allowance(conn, account_id, kind, at)
    if not result["ok"]:
        return result
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Re-read inside the write transaction so parallel scheduler calls cannot
        # overdraw the same customer's cycle.
        result = allowance(conn, account_id, kind, at)
        if not result["ok"]:
            conn.execute("ROLLBACK")
            return result
        cycle = current_cycle(conn, account_id, at)
        usage = dict(cycle["usage"])
        usage[kind] = int(usage.get(kind, 0) or 0) + 1
        conn.execute(
            "UPDATE subscription_cycles SET usage=?, updated_at=? WHERE id=?",
            (json.dumps(usage, separators=(",", ":")), time.time(), cycle["cycle_id"]),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    result["used"] += 1
    result["remaining"] -= 1
    return result
