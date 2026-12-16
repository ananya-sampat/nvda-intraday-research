"""Audit passive-entry eligibility and spread economics without inferring historical fills."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path

import databento as db
import numpy as np
import pandas as pd

from ai_hft.data.databento_loader import discover
from ai_hft.research import DEV, VALID, partitions
from ai_hft.strategy.followup import setup


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results/backtests/passive-readiness"))
    out = parser.parse_args().output
    if out.exists():
        parser.error(f"Output already exists: {out}")
    inventory = []
    for path in discover(Path("data/raw")):
        store = db.DBNStore.from_file(path)
        inventory.append(
            {
                "file": path.name,
                "dataset": store.dataset,
                "schema": str(store.schema),
                "symbols": ",".join(store.symbols),
                "start": str(store.start),
                "end": str(store.end),
            }
        )
    dataset = pd.DataFrame(inventory)
    root = Path("data/processed/research")
    paths = {**partitions(root, *DEV), **partitions(root, *VALID)}
    rows = []
    for day, path in paths.items():
        frame = pd.read_parquet(path)
        direction, _ = setup(frame, "liquidity_reversal")
        candidates = frame.loc[direction.notna(), ["crwv_bid", "crwv_ask"]].copy()
        candidates["side"] = direction.loc[candidates.index]
        if candidates.empty:
            continue
        candidates["arrival"] = candidates.index + pd.Timedelta(milliseconds=100)
        events = pd.read_parquet(
            path.parents[1] / "events" / day / "CRWV.parquet",
            columns=["ts_event", "ts_recv", "action", "quote_valid", "bid", "ask"],
        )
        quote = events.loc[
            events["action"].isin(["A", "C", "M", "R"]) | ~events["quote_valid"]
        ].copy()
        quote["observed"] = quote["ts_event"].where(
            quote["ts_recv"].isna() | quote["ts_event"].ge(quote["ts_recv"]), quote["ts_recv"]
        )
        hit = pd.merge_asof(
            candidates,
            quote.sort_values("observed", kind="stable"),
            left_on="arrival",
            right_on="observed",
        )
        valid = hit["quote_valid"].eq(True) & (hit["arrival"] - hit["ts_event"]).le(
            pd.Timedelta(seconds=2)
        )
        limit = np.where(hit["side"] > 0, hit["crwv_bid"], hit["crwv_ask"])
        same = np.where(hit["side"] > 0, limit == hit["bid"], limit == hit["ask"])
        marketable = np.where(hit["side"] > 0, limit >= hit["ask"], limit <= hit["bid"])
        rows.append(
            {
                "date": day,
                "candidates": len(hit),
                "joinable_touch": int((valid & same).sum()),
                "became_marketable": int((valid & ~same & marketable).sum()),
                "other_price": int((valid & ~same & ~marketable).sum()),
                "stale_or_invalid": int((~valid).sum()),
            }
        )
    quote_diagnostic = pd.DataFrame(rows).assign(
        window=lambda x: np.where(x["date"].le(DEV[1]), "development", "validation")
    )
    i = (
        pd.read_csv("results/backtests/followup/trades.csv")
        .query('recipe == "liquidity_reversal_900" and scenario == "latency_100"')
        .copy()
    )
    i["entry_half_spread"] = i["shares"] * (i["quoted_price"] - i["quote_mid"]).abs()
    i["entry_slippage"] = i["shares"] * (i["price"] - i["quoted_price"]).abs()
    # Sensitivity only: same historical marketable sample, timestamps, size and exits.
    i["fixed_sample_repricing_savings"] = 2 * i["entry_half_spread"] + i["entry_slippage"]
    i["month"] = i["date"].str[:7]
    economics = i.groupby("month")[
        [
            "net_pnl",
            "entry_half_spread",
            "entry_slippage",
            "fixed_sample_repricing_savings",
        ]
    ].sum()
    out.mkdir(parents=True)
    for name, table, index in (
        ("headers", dataset, False),
        ("quote-eligibility", quote_diagnostic, False),
        ("fixed-sample-economics", economics, True),
    ):
        table.to_csv(out / f"{name}.csv", index=index)
    (out / "run.json").write_text(
        json.dumps(
            {
                "development": DEV,
                "validation": VALID,
                "latency_ms": 100,
                "fill_estimation": "unavailable from MBP-1",
                "databento": version("databento"),
                "fixed_sample": "original matched marketable trade ledger; fees and exits held fixed",
            },
            indent=2,
        )
        + "\n"
    )
    print(dataset.groupby(["dataset", "schema"]).size().to_string())
    print(quote_diagnostic.groupby("window").sum(numeric_only=True).to_string())
    print(economics.to_string())


if __name__ == "__main__":
    main()
