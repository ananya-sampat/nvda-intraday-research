"""Join causally sampled features on their common decision clock."""

from __future__ import annotations

import pandas as pd

from ai_hft.features.lead_lag import cross_features
from ai_hft.features.returns import price_features
from ai_hft.features.volatility import volatility_features


def align(nvda: pd.DataFrame, crwv: pd.DataFrame) -> pd.DataFrame:
    """Require identical session grids and preserve asynchronous quote origins."""
    if not nvda.index.equals(crwv.index):
        raise ValueError("NVDA and CRWV must use the same decision grid.")
    return cross_features(
        volatility_features(price_features(nvda))
        .add_prefix("nvda_")
        .join(volatility_features(price_features(crwv)).add_prefix("crwv_"))
    )
