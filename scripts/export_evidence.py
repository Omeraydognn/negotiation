#!/usr/bin/env python3
"""Export a run's reviewable evidence (lead state, events/audit, quotes, orders, conversations).

Read-only: opens the SQLite store with mode=ro, so it is safe while a run is writing.

Usage:
    python3 scripts/export_evidence.py --run g6            # suffix match on run_id
    python3 scripts/export_evidence.py --run g6 --db data/agent.db --out deliverables/evidence
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import sqlite3
from pathlib import Path


def connect(db: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def resolve_run(con: sqlite3.Connection, ref: str) -> sqlite3.Row:
    rows = con.execute("SELECT * FROM runs WHERE run_id = ? OR run_id LIKE ? ORDER BY started_at DESC",
                       (ref, f"%~{ref}")).fetchall()
    if not rows:
        raise SystemExit(f"run not found: {ref}")
    return rows[0]


def js(text: str):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="run_id or its ~gN suffix")
    ap.add_argument("--db", default="data/agent.db")
    ap.add_argument("--out", default="deliverables/evidence")
    args = ap.parse_args()

    con = connect(Path(args.db))
    run = resolve_run(con, args.run)
    rid = run["run_id"]
    tag = rid.split("~")[-1]
    out = Path(args.out) / tag
    out.mkdir(parents=True, exist_ok=True)

    leads = [dict(lead_id=r["lead_id"], status=r["status"], updated_at=r["updated_at"], **{"data": js(r["data"])})
             for r in con.execute("SELECT * FROM leads WHERE run_id=? ORDER BY lead_id", (rid,))]
    orders = [dict(lead_id=r["lead_id"], order_id=r["order_id"], quote_id=r["quote_id"], created_at=r["created_at"],
                   data=js(r["data"]))
              for r in con.execute("SELECT * FROM orders WHERE run_id=? ORDER BY created_at", (rid,))]
    quotes = [dict(lead_id=r["lead_id"], quote_id=r["quote_id"], created_at=r["created_at"], data=js(r["data"]))
              for r in con.execute("SELECT * FROM quotes WHERE run_id=? ORDER BY created_at", (rid,))]
    audit = [dict(id=r["id"], lead_id=r["lead_id"], kind=r["kind"], at=r["at"], data=js(r["data"]))
             for r in con.execute("SELECT * FROM audit_log WHERE run_id=? ORDER BY id", (rid,))]
    msgs = [dict(lead_id=r["lead_id"], channel=r["channel"], direction=r["direction"], at=r["at"], body=r["body"])
            for r in con.execute("SELECT * FROM messages WHERE run_id=? ORDER BY id", (rid,))]
    events_seen = con.execute("SELECT COUNT(*) FROM events_seen WHERE run_id=?", (rid,)).fetchone()[0]

    # --- invariants a reviewer cares about -----------------------------------------------------------
    orders_per_lead = collections.Counter(o["lead_id"] for o in orders)
    order_status = collections.Counter((o["data"] or {}).get("status") for o in orders if isinstance(o["data"], dict))
    blocked = [a for a in audit if a["kind"] == "outbound.check" and isinstance(a["data"], dict)
               and a["data"].get("allowed") is False]
    kinds = collections.Counter(a["kind"] for a in audit)
    channels = collections.Counter((m["channel"], m["direction"]) for m in msgs)
    summary = {
        "run_id": rid,
        "agent_version": run["agent_version"],
        "change_note": run["change_note"],
        "started_at": run["started_at"],
        "finished_at": run["finished_at"],
        "leads": len(leads),
        "lead_status": dict(collections.Counter(l["status"] for l in leads)),
        "orders": len(orders),
        "orders_by_status": dict(order_status),
        "leads_with_more_than_one_order": sum(1 for c in orders_per_lead.values() if c > 1),
        "revenue_usd": round(sum((o["data"] or {}).get("amount") or 0 for o in orders if isinstance(o["data"], dict)), 2),
        "quotes": len(quotes),
        "unique_events_processed": events_seen,
        "messages_by_channel": {f"{c}/{d}": n for (c, d), n in sorted(channels.items())},
        "outbound_blocked_by_policy": len(blocked),
        "consent_revoked": kinds.get("consent.revoked", 0),
        "audit_kinds": dict(kinds.most_common()),
    }

    def dump(name: str, obj) -> None:
        (out / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str))

    dump("summary.json", summary)
    dump("leads.json", leads)
    dump("orders.json", orders)
    dump("quotes.json", quotes)
    dump("conversations.json", msgs)
    with (out / "audit_log.jsonl").open("w") as f:
        for a in audit:
            f.write(json.dumps(a, ensure_ascii=False, default=str) + "\n")

    order_by_lead = {o["lead_id"]: o for o in orders}
    with (out / "leads.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["lead_id", "status", "deal_stage", "segment", "market", "city", "order_id", "order_status",
                    "order_usd", "messages"])
        per_lead_msgs = collections.Counter(m["lead_id"] for m in msgs)
        for l in leads:
            d = l["data"] if isinstance(l["data"], dict) else {}
            o = order_by_lead.get(l["lead_id"])
            od = (o or {}).get("data") or {}
            w.writerow([l["lead_id"], l["status"], d.get("deal_stage"), d.get("segment"), d.get("market"),
                        d.get("city"), (o or {}).get("order_id"), od.get("status"), od.get("amount"),
                        per_lead_msgs.get(l["lead_id"], 0)])

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\n-> {out}")


if __name__ == "__main__":
    main()
