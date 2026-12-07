"""Illustrate the frozen signal rule on invented quotes, without market data."""

import numpy as np
import pandas as pd

from ai_hft.strategy.opening_range import OpeningRangeAcceptance


def main():
    idx = pd.date_range("2026-04-01T13:30:01Z", "2026-04-01T19:59:59Z", freq="s")
    elapsed = np.arange(1, len(idx) + 1)
    mid = np.where(elapsed <= 900, 180 + 0.0005 * elapsed, 181.0)
    frame = pd.DataFrame(
        {"nvda_mid": mid, "nvda_quote_valid": True, "nvda_quote_age_ms": 100.0},
        index=idx,
    )
    model = OpeningRangeAcceptance()
    signals, info = model.generate(frame)
    print("Synthetic quotes only; no fill simulation or P&L.")
    print("Confirmed:", info)
    assert info["status"] == "entry_intent"
    assert signals.notna().sum() == 1
    rejected = frame.copy()
    rejected.loc[pd.Timestamp(info["decision_ts"]), "nvda_mid"] = (
        info["opening_high"] + info["opening_low"]
    ) / 2
    signals, info = model.generate(rejected)
    print("Rejected:", info)
    assert info["status"] == "acceptance_failed"
    assert signals.notna().sum() == 0


if __name__ == "__main__":
    main()
