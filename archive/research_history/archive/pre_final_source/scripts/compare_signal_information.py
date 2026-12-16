"""Compare local and NVDA predictors on identical labeled validation rows."""

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ai_hft.research import DEV, VALID, partitions

LOCAL = ["crwv_imbalance", "crwv_ofi_5s", "crwv_ofi_persistence_30s"]
NVDA = ["nvda_ret_5s", "nvda_return_shock_5s", "nvda_ofi_persistence_30s"]
GROUPS = {"CRWV order flow": LOCAL, "NVDA": NVDA, "Combined": LOCAL + NVDA}


def main() -> None:
    root = Path("data/processed/research")
    data = {}
    for day, path in {**partitions(root, *DEV), **partitions(root, *VALID)}.items():
        frame = pd.read_parquet(path, columns=["crwv_mid", *LOCAL, *NVDA])
        mid = frame.pop("crwv_mid")
        for horizon in (60, 600):
            frame[str(horizon)] = 10_000 * np.log(mid.shift(-horizon) / mid)
        data[day] = frame.iloc[::15]
    rows = []
    for month in ("2026-08", "2026-09"):
        training = pd.concat([frame for day, frame in data.items() if day[:7] < month])
        testing = pd.concat([frame for day, frame in data.items() if day.startswith(month)])
        for horizon in ("60", "600"):
            columns = [*LOCAL, *NVDA, horizon]
            train = training[columns].dropna()
            test = testing[columns].dropna()
            for group, features in GROUPS.items():
                model = make_pipeline(StandardScaler(), Ridge(alpha=100)).fit(
                    train[features], train[horizon]
                )
                forecast = model.predict(test[features])
                actual = test[horizon].to_numpy()
                nonzero = actual != 0
                rows.append(
                    {
                        "fold": month,
                        "horizon_seconds": int(horizon),
                        "predictors": group,
                        "paired_rows": len(test),
                        "r2_vs_zero": 1
                        - (np.square(forecast - actual).sum() / np.square(actual).sum()),
                        "direction_accuracy_nonzero": (
                            np.sign(forecast[nonzero]) == np.sign(actual[nonzero])
                        ).mean(),
                    }
                )
    result = pd.DataFrame(rows)
    result.to_csv("results/tables/paired-information.csv", index=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
