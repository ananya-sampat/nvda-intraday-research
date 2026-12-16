"""Socket-free, read-only operational monitor. No cross-day leaderboard or order controls."""

from __future__ import annotations

import math
import os
import sqlite3
import tempfile
import time
from datetime import datetime
from html import escape
from pathlib import Path
from string import Template

from .common import NAMES, NS, NY, PRIMARY, PRIVATE, RESERVE, SAFETY
from .journal import snapshot

LABELS = ["Original ORB", "Delay · 5 min", "LSMC · entry", "Immediate control", "Cash"]
MISSING = "—"


def money(v, precision=2):
    if v is None or not math.isfinite(v):
        return MISSING
    return ("−" if v < 0 else "") + "$" + f"{abs(v):,.{precision}f}"


def num(v, suffix="", places=1):
    if v is None or not math.isfinite(v):
        return MISSING
    return f"{v:,.{places}f}{suffix}"


def et(ns):
    return datetime.fromtimestamp(int(ns) / NS, NY).strftime("%H:%M:%S") if ns else MISSING


def card(name, value, detail):
    return f"<section><small>{escape(name)}</small><b>{escape(str(value))}</b><span>{escape(detail)}</span></section>"


def gauge(low, high, mid):
    if None in (low, high, mid):
        return '<div class="empty">Waiting for a valid quote and 15 completed minutes</div>'
    span = max(0.01, high - low)
    lo = min(low, mid) - span * 0.18
    hi = max(high, mid) + span * 0.18

    def pct(x):
        return 100 * (x - lo) / (hi - lo)

    return f"""<div class="track"><div class="range" style="left:{pct(low):.3f}%;width:{pct(high) - pct(low):.3f}%"></div>
        <i style="left:{pct(mid):.3f}%"></i></div><div class="ends"><span>Low {money(low)}</span>
        <span>Opening range</span><span>High {money(high)}</span></div>"""


def render(s, watch=False):
    symbol = s.get("symbol", PRIMARY.symbol)
    live = s.get("live", False)
    lsmc = s.get("lsmc") or {}
    low, high = s.get("range", [None, None])
    p = s.get("price")
    now_ms = time.time_ns() // 1_000_000
    status = s.get("status", "waiting")
    complete = s.get("last_record") == "close"
    stopped = s.get("last_record") == "failure" or s.get("errors")
    expired = live and now_ms - s.get("updated_ms", 0) > 3000
    healthy = (
        s.get("connected")
        and not s.get("halted")
        and not stopped
        and not expired
        and s.get("fresh")
    )
    state = (
        "Quarantined"
        if stopped
        else "Session closed"
        if complete
        else "Updating"
        if healthy
        else "Stale or paused"
    )
    direction = {0: "Undecided", 1: "Long", -1: "Short"}.get(s.get("breakout"), MISSING)
    decision = lsmc.get("action", "pending")
    values = [
        (
            symbol + " · midpoint",
            money(p, 3),
            f"Bid {money(s.get('bid'))}   ·   Ask {money(s.get('ask'))}",
        ),
        ("Breakout", direction, s.get("signal", "waiting").replace("_", " ")),
        ("LSMC · " + decision, num(lsmc.get("entry_value_bps"), " bp", 2), "Immediate entry value"),
        (
            "Continuation",
            num(lsmc.get("continuation_value_bps"), " bp", 2),
            "Decision minute " + str(lsmc.get("step", MISSING)) + " / 10",
        ),
    ]
    rows = []
    fills = []
    for name, label in zip(NAMES, LABELS, strict=True):
        d = s.get("portfolios", {}).get(name, {})
        fraction = d.get("shares", 0) / d["desired"] if d.get("desired") else None
        fill = d.get("last_fill") or {}
        order = d.get("last_order") or {}
        amount = f"{fill['qty']:,} @ {money(fill['price'], 4)}" if fill else MISSING
        width = 0 if fraction is None else min(100, max(0, fraction * 100))
        completion = MISSING if fraction is None else f"{width:.1f}%"
        cells = [
            label,
            (d.get("reason") or d.get("state", MISSING)).replace("_", " "),
            num(d.get("inventory"), "", 0),
            money(d.get("exposure"), 0),
            money(d.get("cash"), 0),
            money(d.get("realized")),
            money(d.get("unrealized")),
            money(d.get("costs")),
        ]
        rows.append(
            "<tr>"
            + "".join(f"<td>{escape(v)}</td>" for v in cells[:2])
            + f'<td>{completion}<div class="bar"><em style="width:{width:.3f}%"></em></div></td>'
            + "".join(f"<td>{escape(v)}</td>" for v in cells[2:])
            + "</tr>"
        )
        details = [
            label,
            num(d.get("desired"), "", 0),
            num(d.get("shares"), "", 0),
            num(d.get("sold"), "", 0),
            num(d.get("orders"), "", 0),
            num(d.get("fills"), "", 0),
            num(d.get("rejected"), "", 0),
            order.get("state", MISSING).replace("_", " "),
            et(fill.get("ns")),
            amount,
        ]
        fills.append("<tr>" + "".join(f"<td>{escape(v)}</td>" for v in details) + "</tr>")
    health = [
        ("Quote age", num(s.get("quote_age_ms"), " ms")),
        ("Capture", num(s.get("capture_ms"), " ms", 2)),
        ("Delivery", num(s.get("delivery_ms"), " ms", 2)),
        ("Processing", num(s.get("processing_ms"), " ms", 2)),
        ("Records", num(s.get("messages"), "", 0)),
        ("Duplicates", num(s.get("duplicate"), "", 0)),
        ("Late", num(s.get("out_of_order"), "", 0)),
    ]
    state_detail = " · ".join(s.get("errors", [])) or ("Halt" if s.get("halted") else "")
    return Template(Path(__file__).with_name("monitor.html").read_text()).substitute(
        refresh='<meta http-equiv="refresh" content="2">' if watch else "",
        symbol=escape(symbol),
        dataset=escape(s.get("dataset", PRIMARY.dataset)),
        session=escape(s.get("session", MISSING)),
        clock=et(s.get("time")),
        badge="Historical replay" if not live else "Live observations",
        state=escape(state),
        detail=escape(state_detail),
        mode=escape(s.get("version", "—")),
        active="healthy" if healthy or complete else "alert",
        cards="".join(card(*item) for item in values),
        gauge=gauge(low, high, p),
        rows="".join(rows),
        fills="".join(fills),
        risk=f"{SAFETY['max_shares']:,} shares · {money(SAFETY['exposure_usd'], 0)} exposure backstop",
        limits=f"{money(RESERVE, 0)} reserve · $2,000,000 request · $25,000 sizing risk",
        stats="".join(f"<div><small>{a}</small><strong>{b}</strong></div>" for a, b in health),
        model=escape(s.get("model", MISSING)),
        live="true" if live and not complete else "false",
        stamp=int(s.get("updated_ms", 0)),
        status=escape(status),
    )


def export(path, watch=False):
    folder = PRIVATE / "monitor"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    output = folder / "index.html"
    print(output.resolve().as_uri(), flush=True)
    while True:
        try:
            state = snapshot(path) if path and path.is_file() else {}
        except sqlite3.OperationalError:
            state = {"errors": ["Journal unavailable"]}
        html = render(state, watch)
        with tempfile.NamedTemporaryFile(dir=folder, mode="w", delete=False) as f:
            f.write(html)
        os.replace(f.name, output)
        if not watch:
            return output
        time.sleep(1)
