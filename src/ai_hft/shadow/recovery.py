"""Reconstruct hypothetical cash, lots and open-order risk without replaying fills."""

from __future__ import annotations

import json
import math
from collections import deque

from .common import MS, NAMES, NS, RESERVE, SAFETY, SPEC, session
from .journal import readonly

LIFE = {
    "submitted",
    "acknowledged",
    "filled",
    "partially_filled",
    "rejected",
    "expired",
    "canceled",
}


def check(actual, expected, reason):
    if not math.isclose(actual, expected, rel_tol=0, abs_tol=1e-5):
        raise ValueError(reason)


def rebuild_fill(b, o, d, stamp, lots, partial):
    q = d["qty"]
    side = o["side"]
    if (
        not o.get("ack")
        or o.get("filled")
        or not 0 < q <= o["quantity"]
        or partial != (q < o["quantity"])
        or not d["simulated"]
        or not d["touch"] > 0
        or d["signed"] != side * q
        or stamp != o["arrival_ns"]
        or d["fill_ns"] != stamp
        or d["submitted_ns"] != o["submitted_ns"]
        or d["quote_processed_ns"] > stamp
        or not 0 <= stamp - d["quote_exchange_ns"] <= SAFETY["max_quote_age_ms"] * MS
        or q > d["credit"]
        or d["entry"] != o["entry"]
        or side * (d["touch"] - o["limit"]) > 1e-9
    ):
        raise ValueError("Impossible simulated fill")
    check(d["fee"], max(0.35, 0.008 * q), "Commission mismatch")
    check(d["price"], d["touch"] * (1 + side * 0.0001), "Adverse slippage mismatch")
    o["filled"] = q
    if o["entry"]:
        lots.append([q, d["price"], stamp])
        b["entered"] += q
        b["entry"] += q * d["price"]
        leg = b["entered"]
    else:
        if q > abs(b["inventory"]):
            raise ValueError("Excess liquidation")
        b["sold"] += q
        b["exit"] += q * d["price"]
        leg = b["sold"]
        left = q
        while left:
            lot = lots[0]
            remove = min(left, lot[0])
            if b["side"] < 0:
                b["borrow"] += lot[1] * remove * 0.10 * (stamp - lot[2]) / (365.25 * 86400 * NS)
            left -= remove
            lot[0] -= remove
            if lot[0] == 0:
                lots.popleft()
    b["inventory"] += d["signed"]
    b["fees"] += d["fee"]
    b["cash"] = RESERVE + b["side"] * (b["exit"] - b["entry"]) - b["fees"] - b["borrow"]
    b["spread"] += abs(d["touch"] - d["mid"]) * q
    b["slip"] += abs(d["price"] - d["touch"]) * q
    b["gross"] -= d["signed"] * d["mid"]
    b["impact"] += d["mid"] * (leg**1.5 - (leg - q) ** 1.5)
    b["fills"] += 1
    if b["inventory"] != d["inventory"] or b["entered"] > b["desired"]:
        raise ValueError("Inventory mismatch")
    for field in ("cash", "borrow", "spread", "slippage"):
        check(
            b["slip" if field == "slippage" else field], d[field], "Fill ledger mismatch: " + field
        )


def close_check(b, out, prior):
    if (
        b["inventory"]
        or b["pending"]
        or b["fills"] != out["fills"]
        or b["submitted"] != out["orders"]
        or b["entered"] != out["shares"]
        or b["sold"] != out["sold"]
        or out["unresolved_shares"]
    ):
        raise ValueError("Closing portfolio mismatch")
    for k, v in (
        ("cash", "end_cash"),
        ("fees", "commissions"),
        ("gross", "gross_pnl_usd"),
        ("borrow", "borrow"),
        ("slip", "slippage"),
        ("spread", "spread"),
    ):
        check(b[k], out[v], "Closing value mismatch: " + k)
    net = b["cash"] - RESERVE
    check(net, out["base_net_pnl_usd"], "Net cash mismatch")
    check(net, b["gross"] - b["spread"] - b["slip"] - b["fees"] - b["borrow"], "Costs mismatch")
    if not b["entered"]:
        # A valid no-fill session has no P&L, including both overlays.
        for key in ("y05_net_pnl_usd", "k25_net_pnl_usd"):
            check(0.0, out.get(key, 0.0), "Nonzero no-trade impact")
        return
    y = b["impact"] * 0.5 * prior["rv"] / math.sqrt(prior["volume"])
    check(net - y, out["y05_net_pnl_usd"], "Impact mismatch")
    if min(out["entry_volume"], out["exit_volume"]) > 0:
        stress = 25e-4 * (
            b["entry"] * math.sqrt(b["entered"] / out["entry_volume"])
            + b["exit"] * math.sqrt(b["sold"] / out["exit_volume"])
        )
        check(net - stress, out["k25_net_pnl_usd"], "Participation mismatch")
    elif out["k25_net_pnl_usd"] is not None:
        raise ValueError("Undefined participation stress")


def recover(path, verified):
    """Inspect an interrupted ledger or cross-check a close. Never invent a position repair."""
    books = {
        k: {
            "cash": RESERVE,
            "inventory": 0,
            "pending": None,
            "fills": 0,
            "fees": 0.0,
            "borrow": 0.0,
            "gross": 0.0,
            "spread": 0.0,
            "slip": 0.0,
            "submitted": 0,
            "entered": 0,
            "sold": 0,
            "entry": 0.0,
            "exit": 0.0,
            "side": 0,
            "desired": 0,
            "impact": 0.0,
        }
        for k in NAMES
    }
    orders = {}
    lots = {k: deque() for k in NAMES}
    approvals = {}
    liquidating = set()
    db = readonly(path)
    fresh = True
    captures = []
    authenticated = False
    forensic = verified.get("forensic_only", False)
    start = verified["start"]
    live = start["mode"] == "live"
    decisions = []
    cal = session(start["session"], full=True) if live and not forensic else None
    try:
        db.execute("BEGIN")
        head = db.execute("SELECT hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        if not head or head[0] != verified["head"]:
            raise ValueError("Journal changed after verification")
        for k, stamp, wall, raw in db.execute(
            "SELECT kind,sim_ns,wall_ns,payload FROM events ORDER BY seq"
        ):
            if cal and (
                (k == "start" and not cal.start - 3600 * NS <= wall < cal.start)
                or (k == "close" and (stamp != cal.end or wall < cal.end))
            ):
                fresh = False
            if k == "decision":
                d = json.loads(raw)
                if d.get("lsmc"):
                    decisions.append(d["lsmc"])
                if (
                    d["input_through_ns"] > d["decision_ns"]
                    or d["quote_processed_ns"] > d["input_through_ns"]
                    or d["input_through_ns"] != stamp
                    or d["model_sha256"] != start["model"]
                ):
                    raise ValueError("Decision provenance failure")
                if live and (
                    not stamp <= d["decision_ns"] <= wall
                    or wall - stamp > SAFETY["max_processing_lag_ms"] * MS
                ):
                    fresh = False
            if k == "capture":
                captures.append(json.loads(raw))
            if k not in LIFE | {"risk", "parent", "risk_exit", "kill"}:
                continue
            d = json.loads(raw)
            if d.get("instrument") != start.get("instrument"):
                raise ValueError("Cross-instrument ledger")
            name = d["portfolio"]
            b = books[name]
            if k == "parent":
                if (
                    b["desired"]
                    or not 0 < d["shares"] <= SAFETY["max_shares"]
                    or d["direction"] not in (-1, 1)
                ):
                    raise ValueError("Invalid parent")
                if d["shares"] * d["origin"] > SPEC["capital"]["entry_request_ceiling_usd"] + 0.001:
                    raise ValueError("Excess requested notional")
                b.update(desired=d["shares"], side=d["direction"])
                continue
            if k in ("risk_exit", "kill"):
                liquidating.add(name)
                continue
            if k == "risk":
                if d["allowed"]:
                    approvals[name] = (stamp, d)
                continue
            oid = d["id"]
            if k == "submitted":
                if live and not stamp <= d["submitted_ns"] <= wall < d["arrival_ns"]:
                    fresh = False
                if b["pending"] or oid in orders or not 0 < d["quantity"] <= SAFETY["max_shares"]:
                    raise ValueError("Overlapping, duplicate or invalid child")
                if (
                    not d["quote_processed_ns"]
                    <= d["decision_ns"]
                    == stamp
                    <= d["submitted_ns"]
                    <= d["ack_ns"]
                    <= d["arrival_ns"]
                ):
                    raise ValueError("Invalid submission clock")
                if d["arrival_ns"] - d["submitted_ns"] != start["execution"]["latency_ms"] * MS:
                    raise ValueError("Latency mismatch")
                when, risk = approvals.pop(name)
                if (
                    when != stamp
                    or risk["order_qty"] != d["quantity"]
                    or risk["entry"] != d["entry"]
                    or risk["inventory"] != abs(b["inventory"])
                    or d["entry"] == (name in liquidating)
                    or d["quantity"] > d["depth"] * 0.25
                    or (
                        d["entry"]
                        and b["entered"] + d["quantity"] > min(b["desired"], int(risk["budget"]))
                    )
                    or d["side"] != (b["side"] if d["entry"] else -b["side"])
                ):
                    raise ValueError("Unapproved order")
                check(d["quote"] * (1 + d["side"] * 0.0002), d["limit"], "Invalid collar")
                orders[oid] = d
                b["pending"] = oid
                b["submitted"] += 1
                continue
            if b["pending"] != oid:
                raise ValueError("Unlinked order event")
            o = orders[oid]
            if k == "acknowledged":
                if o.get("ack") or stamp != o["ack_ns"]:
                    raise ValueError("Bad acknowledgment")
                o["ack"] = True
            if k in {"filled", "partially_filled"}:
                rebuild_fill(b, o, d, stamp, lots[name], k == "partially_filled")
            if k in {"filled", "canceled", "rejected", "expired"}:
                if o["quantity"] != o.get("filled", 0) + d.get("unfilled", 0):
                    raise ValueError("IOC residual does not reconcile")
                b["pending"] = None
        if verified.get("terminal") == "close" and not forensic:
            for name, b in books.items():
                close_check(b, verified["outcomes"][name], start.get("forecast"))
            if live:
                if not fresh or not verified["anchors"] or len(captures) != 1:
                    raise ValueError("Missing live evidence or delayed decision")
                authenticated = True
    finally:
        db.close()
    return {
        "books": books,
        "requires_reconciliation": any(b["inventory"] or b["pending"] for b in books.values()),
        "terminal": verified["terminal"],
        "decision_clocks_valid": fresh,
        "forensic_only": forensic,
        "verified_live_close": authenticated,
        "captures": captures,
        "steps": decisions,
    }
