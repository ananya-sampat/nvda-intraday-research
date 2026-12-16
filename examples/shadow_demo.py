"""Local walk-through using only generated quotes, prints and regression targets.

Does not read research sessions, enroll a study, save a model, call a broker,
or connect to a network. Run from the checkout with an editable installation.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from ai_hft.optimal_stopping import fit_stopping_models
from ai_hft.shadow.common import NS, Instrument, session
from ai_hft.shadow.dashboard import render
from ai_hft.shadow.engine import Engine
from ai_hft.shadow.market import Market
from ai_hft.shadow.models import Monthly

PRODUCT = Instrument("DEMO")
VIEWS = {
    1020: (
        "index",
        "Confirmation",
        "One break has confirmed. The original policy can start immediately.",
    ),
    1120: (
        "exercise",
        "Exercise",
        "The example regression has chosen to enter. The five-minute delay is still running.",
    ),
    1390: (
        "orders",
        "Partial fills",
        "Each simulated portfolio consumes a separate copy of the same displayed book.",
    ),
    1620: (
        "risk",
        "Stop",
        "A price decline trips the protective barrier. Liquidation also takes time.",
    ),
    1850: (
        "flat",
        "Flat",
        "All inventory is flat again. This example stops here and produces no performance record.",
    ),
}


class MemoryOnly:
    """Render a volatile state. No receipts, operational logs or outcome tables."""

    stream = "synthetic-demo"
    witness = None

    def record(self, kind, time, values):
        if kind == "failure":
            raise RuntimeError("Invalid educational fixture")

    def publish(self, state):
        self.view = state

    def flush(self):
        pass

    def commit_orders(self, t):
        pass


def snapshots():
    # Fix a calendar date to exercise the real exchange clock. No market file is opened.
    day = session("2026-08-03", full=True)
    # Identical synthetic training paths give intercept-only predictions. Exercise
    # values at k=0 and k=1 are chosen solely to illustrate waiting then entering.
    x = np.zeros((65, 11, 6))
    y = np.tile([1.0, 3.0] + [-1.0] * 9, (65, 1))
    model = Monthly(
        "2026-08",
        "illustrative",
        "fixture-only",
        len(x),
        "2026-07-30",
        fit_stopping_models(x, y),
        PRODUCT,
    )
    forecast = {"instrument": PRODUCT.key, "source_days": ["2026-07-30"], "volume": 5e6, "rv": 0.02}
    sink = MemoryOnly()
    engine = Engine(day, model, forecast, sink, product=PRODUCT, live=False, source="synthetic")
    for i in range(1, max(VIEWS) + 1):
        # Fifteen minute-end samples. A break and acceptance, then an adverse move.
        t = day.start + i * NS
        if i <= 900:
            price = 100.0 + 0.10 * ((i // 60) % 3)
        elif i < 1450:
            price = 100.34 + 0.01 * ((i // 5) % 4)
        else:
            price = 99.30 + 0.01 * ((i // 5) % 4)
        for seq, action in enumerate(("T", "A")):
            depth = 1600 if i % 2 else 400
            engine.market(
                Market(
                    t,
                    t,
                    t,
                    t,
                    2 * i + seq,
                    action,
                    0,
                    "B",
                    price,
                    2500 if not seq else 1,
                    price - 0.005,
                    price + 0.005,
                    depth,
                    depth,
                    PRODUCT,
                )
            )
        engine.advance(t)
        if i in VIEWS:
            engine.publish(t)
            if engine.failures:
                raise RuntimeError("Demo engine quarantined")
            yield (
                i,
                dict(sink.view, session="Training clock", dataset="Generated events", updated_ms=0),
            )


def pages():
    for step, state in snapshots():
        name, _, explanation = VIEWS[step]
        links = " &nbsp; ".join(
            f'<a style="color:#00595d;text-decoration:underline" href="{path}.html">{i}. {label}</a>'
            if path != name
            else f"<b>{i}. {label}</b>"
            for i, (path, label, _) in enumerate(VIEWS.values(), start=1)
        )
        intro = (
            '<nav style="padding:14px;text-align:center;background:#fff1c9;color:#183653;line-height:1.7">'
            "<strong>SYNTHETIC DEMO</strong> &nbsp; Generated tape and toy regression. No historical or live results."
            f"<br>{links}<br>{explanation}</nav>"
        )
        html = (
            render(state)
            .replace("Historical replay", "Synthetic snapshot")
            .replace("Updating", "Demo snapshot")
        )
        yield (
            name + ".html",
            html.replace("<body>", "<body>" + intro).replace(
                "DEMO | Shadow operations", "Synthetic demo | Shadow operations"
            ),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/shadow-demo"))
    folder = parser.parse_args().out
    generated = dict(pages())
    folder.mkdir(parents=True, exist_ok=True)
    for name, body in generated.items():
        dest = folder / name
        if dest.exists():
            if dest.read_text() != body:
                raise FileExistsError(
                    "Different file already exists. Use --out with a fresh folder."
                )
        else:
            with dest.open("x", encoding="utf-8") as handle:
                handle.write(body)
    print((folder / "index.html").resolve().as_uri())


if __name__ == "__main__":
    main()
