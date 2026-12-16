"""Queue an internal Rachel demo from an existing unpaid checkout.

Run only on the Rachel server with access to the shop database. This creates a
separate zero-revenue order; it never changes the payment status of the source
checkout or calls the payment provider.
"""

import argparse
import json

import core


def queue_demo(source_id: str) -> str:
    core.init_db()
    db = core.db()
    source = db.execute("SELECT * FROM orders WHERE id=?", (source_id,)).fetchone()
    if source is None:
        raise ValueError("Source order does not exist")
    if source["kind"] != "one_time":
        raise ValueError("Source must be a one-time checkout")
    if source["status"] not in ("pending_payment", "expired"):
        raise ValueError("Source must be unpaid or expired")
    snapshot = json.loads(source["package_snapshot"])
    if not snapshot.get("shorts") and not snapshot.get("poster") and not snapshot.get("carousel"):
        raise ValueError("Source has no content selected")

    # One source checkout yields at most one internal demo, so retries are safe.
    pay_ref = "internal-demo:" + source_id
    existing = db.execute(
        "SELECT id FROM orders WHERE kind='internal_demo' AND pay_ref=?", (pay_ref,)
    ).fetchone()
    if existing:
        return existing["id"]

    oid = "RCH-" + __import__("time").strftime("%y%m%d") + "-" + core.new_id(6).upper()
    now = core.now()
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute(
            """INSERT INTO orders(
                id, customer_id, business_id, preview_id, kind, package,
                package_snapshot, amount_idr, status, tts_provider, pay_provider,
                pay_ref, is_test, paid_at, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                oid, source["customer_id"], source["business_id"],
                source["preview_id"], "internal_demo", source["package"],
                source["package_snapshot"], 0, "paid", source["tts_provider"],
                "internal", pay_ref, 0, now, now, now,
            ),
        )
        db.execute(
            "INSERT INTO jobs(order_id,status,run_after,created_at,updated_at) VALUES(?,?,?,?,?)",
            (oid, "queued", now, now, now),
        )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    core.log(oid, "internal demo queued from " + source_id)
    return oid


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_order", help="Existing unpaid Rachel checkout ID")
    args = parser.parse_args()
    print(queue_demo(args.source_order))
