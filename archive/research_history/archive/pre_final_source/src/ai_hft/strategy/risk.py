"""Shared account, quote, and session restrictions."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Risk:
    capital: float = 25_000
    exposure: float = 10_000
    risk_per_trade: float = 10
    max_shares: int = 75
    daily_loss: float = 125
    max_spread_bps: float = 8
    edge_margin_bps: float = 1
    stop_bps: float = 20
    target_bps: float = 30
    entry_open_seconds: int = 300
    liquidation_seconds: int = 90

    def __post_init__(self) -> None:
        if (
            min(
                self.capital,
                self.exposure,
                self.risk_per_trade,
                self.max_shares,
                self.daily_loss,
                self.max_spread_bps,
                self.stop_bps,
                self.target_bps,
            )
            <= 0
        ):
            raise ValueError("Capital, risk limits, and exit thresholds must be positive.")
        if min(self.edge_margin_bps, self.entry_open_seconds, self.liquidation_seconds) < 0:
            raise ValueError("Margins and session buffers must be nonnegative.")
