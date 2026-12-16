"""One-position cash and inventory ledger."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Portfolio:
    cash: float
    inventory: int = 0

    def fill(self, signed_shares: int, price: float, fee: float) -> None:
        """Apply one signed fill and its explicit cash fee."""
        self.cash -= signed_shares * price + fee
        self.inventory += signed_shares

    def equity(self, mark: float) -> float:
        """Mark the open inventory at the given price."""
        return self.cash + self.inventory * mark
