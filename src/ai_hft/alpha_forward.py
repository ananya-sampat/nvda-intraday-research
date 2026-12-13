"""A quote-only, prefix-limited adapter for the frozen non-trading forecast.

The adapter is independent of the research extractor. The caller supplies a complete
prefix from a scheduled full session. Never request a full-day market file here.
"""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.alpha import shadow
from ai_hft.strategy.opening_range import OpeningRangeConfig

FIELDS = (
    "quote_available",
    "quote_ts_event",
    "quote_ts_recv",
    "quote_valid",
    "bid",
    "ask",
    "bid_size",
    "ask_size",
)
COLUMNS = ["nvda_" + v for v in FIELDS]
TZ = "America/New_York"
NS = 1_000_000_000


@dataclass(frozen=True)
class Decision:
    date: str
    available_ns: int
    status: str
    side: int | None = None
    feature: float | None = None
    window_start_exclusive_ns: int | None = None
    window_end_inclusive_ns: int | None = None


def validate_prefix(prefix):
    """Allow only the eight observable fields and one gap-free regular-session grid."""
    if not isinstance(prefix.index, pd.DatetimeIndex) or prefix.index.tz is None:
        raise ValueError("A timezone-aware clock is required")
    if sorted(prefix.columns) != sorted(COLUMNS):
        raise ValueError("Only the quote prefix is allowed")
    t = prefix.index
    if not len(t) or len(t) % 60 or len(t) > 121 * 60:
        raise ValueError("Expect a completed minute through minute 121")
    local = t[0].tz_convert(TZ)
    opened = local.normalize() + pd.Timedelta(hours=9, minutes=30)
    if local != opened + pd.Timedelta(seconds=1) or np.any(np.diff(t.as_unit("ns").asi8) != NS):
        raise ValueError("Missing, duplicate or irregular grid endpoint")
    q = prefix.rename(columns=lambda c: c.removeprefix("nvda_"))
    if not pd.api.types.is_bool_dtype(q.quote_valid) or q.quote_valid.isna().any():
        raise ValueError("Explicit quote validity required")
    valid = q.quote_valid.to_numpy(dtype=bool)
    clocks = q[list(FIELDS[:3])]
    if any(not isinstance(c, pd.DatetimeTZDtype) for c in clocks.dtypes):
        raise ValueError("Exchange, receipt and availability clocks must be timezone-aware")
    absent = clocks.isna()
    if (absent.any(axis=1) & (~absent.all(axis=1) | valid)).any():
        raise ValueError("Incomplete quote clock")
    if (
        q.quote_available.gt(t)
        | q.quote_ts_event.gt(q.quote_available)
        | q.quote_ts_recv.gt(q.quote_available)
    ).any() or not q.quote_available.dropna().is_monotonic_increasing:
        raise ValueError("Missing or late quote availability")
    if (valid & (t - q.quote_ts_event > pd.Timedelta(seconds=2))).any():
        raise ValueError("Stale quote presented as valid")
    values = q[list(FIELDS[4:])].to_numpy(dtype=float)
    if (
        not np.isfinite(values[valid]).all()
        or np.any(values[valid] <= 0)
        or np.any(values[valid, 0] >= values[valid, 1])
    ):
        raise ValueError("Invalid price or depth")
    return q, valid, values, local.date().isoformat()


def resolve(prefix):
    """Return None until resolved. A resolved input must stop exactly at resolution.

    This independent first-passage calculation has no data-dependent end-of-day cutoff.
    All eligible decisions occur before 11:32 on a pre-enrolled full session.
    """
    q, valid, book, day = validate_prefix(prefix)
    cfg = OpeningRangeConfig()
    n = len(q) // 60
    if n < cfg.range_minutes:
        return None
    mid = (book[:, 0] + book[:, 1]) / 2
    anchors = np.where(valid, mid, np.nan)[59::60]
    start = anchors[: cfg.range_minutes]
    if not np.isfinite(start).all():
        raise ValueError("Incomplete opening observations")
    high, low = start.max(), start.min()
    now = int(q.index[-1].value)
    if 1e4 * np.log(high / low) < cfg.min_range_bps:
        if n != cfg.range_minutes:
            raise ValueError("Prefix extends beyond a final decision")
        return Decision(day, now, "range_too_narrow")
    eligible = anchors[cfg.range_minutes : cfg.last_breakout_minute]
    crosses = np.flatnonzero((eligible > high) | (eligible < low))
    if not len(crosses):
        if n < cfg.last_breakout_minute:
            return None
        if n != cfg.last_breakout_minute:
            raise ValueError("Prefix extends beyond a final decision")
        return Decision(day, now, "no_breakout")
    first = int(crosses[0]) + cfg.range_minutes
    confirmation = first + cfg.acceptance_minutes
    if n <= confirmation:
        return None
    if n != confirmation + 1:
        raise ValueError("Prefix extends beyond a final decision")
    side = 1 if anchors[first] > high else -1
    if not np.isfinite(anchors[confirmation]):
        raise ValueError("Missing confirmation observation")
    if (side == 1 and anchors[-1] <= high) or (side == -1 and anchors[-1] >= low):
        return Decision(day, now, "acceptance_failed")
    used = slice(len(q) - 300, len(q) - 60)
    if valid[used].sum() != 240:
        raise ValueError("Incomplete pre-confirmation window")
    bid, ask, bid_q, ask_q = book[used].T
    # Independent form of half-spread times normalized depth imbalance.
    micro = (ask * bid_q + bid * ask_q) / (bid_q + ask_q)
    x = float(1e4 * side * np.mean((micro - mid[used]) / mid[used]))
    return Decision(day, now, "entry_intent", side, x, now - 300 * NS, now - 60 * NS)


def calendar_hash(calendar):
    """Digest of the official, pre-enrolled sequence of ISO dates, one LF per date."""
    return sha256(("\n".join(calendar) + "\n").encode("ascii")).hexdigest()


def verify_enrollment(calendar, parameters_sha256, calendar_sha256):
    """External custody is needed to attest that these dates were registered before access."""
    spec = shadow.frozen()
    dates = list(calendar)
    if (
        len(dates) != spec["prospective_sessions"]
        or dates != sorted(set(dates))
        or dates[0] <= spec["as_of"]
        or any(pd.Timestamp(d).date().isoformat() != d for d in dates)
        or calendar_hash(dates) != calendar_sha256
    ):
        raise ValueError("Ineligible or changed forward calendar")
    if parameters_sha256 != sha256(shadow.FREEZE.read_bytes()).hexdigest():
        raise ValueError("Parameters differ from the enrollment")
    return dates, spec


def prefix_digest(prefix):
    """Use canonical UTC nanoseconds and little-endian column buffers in a fixed order."""
    h = sha256(prefix.index.as_unit("ns").asi8.astype("<i8").tobytes())
    for name in COLUMNS:
        s = prefix[name]
        h.update(name.encode("ascii"))
        if isinstance(s.dtype, pd.DatetimeTZDtype):
            h.update(s.dt.as_unit("ns").astype("int64").to_numpy(dtype="<i8").tobytes())
        elif name.endswith("valid"):
            h.update(s.to_numpy(dtype="u1").tobytes())
        else:
            h.update(s.to_numpy(dtype="<f8").tobytes())
    return h.hexdigest()


def payload(prefix, calendar, parameters_sha256, calendar_sha256):
    """Produce a serializable research record. No model fitting or outcome inputs."""
    dates, spec = verify_enrollment(calendar, parameters_sha256, calendar_sha256)
    decision = resolve(prefix)
    if decision is None:
        return None
    if decision.date not in dates:
        raise ValueError("Session not enrolled")
    state = asdict(decision)
    state["parameters_sha256"] = parameters_sha256
    state["calendar_sha256"] = calendar_sha256
    state["intent_id"] = f"NVDA/{decision.date}/{decision.available_ns}"
    state["forecast"] = shadow.predict(decision.feature, spec) if decision.side else None
    state["status"] = "forecast" if decision.side else "no_intent"
    state["resolution"] = decision.status
    state["prefix_sha256"] = prefix_digest(prefix)
    return state


def write_once(directory, record):
    """Create one file per day. A separate custodian must attest to the timing of the digest."""
    folder = Path(directory)
    folder.mkdir(exist_ok=True, parents=True)
    day = record["date"]
    if pd.Timestamp(day).date().isoformat() != day or "actual" in record:
        raise ValueError("Invalid date or outcome in forecast payload")
    content = (
        json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()
    with (folder / f"{day}.json").open("xb") as target:
        target.write(content)
    return sha256(content).hexdigest()


def sealed_score(directory, calendar, parameters_sha256, calendar_sha256, seals, outcomes):
    """One complete readout with independently stored receipt digests and outcome records.

    External custody attests to the separation of data and to calendar completeness.
    No per-day error, interim estimate or leaderboard is returned.
    """
    dates, _ = verify_enrollment(calendar, parameters_sha256, calendar_sha256)
    if set(seals) != set(dates) or set(outcomes.columns) != {"date", "intent_id", "actual"}:
        raise ValueError("Incomplete receipt calendar or unexpected outcome schema")
    if outcomes.date.tolist() != dates:
        raise ValueError("Incomplete or out-of-order outcome calendar")
    joined = []
    for day, identity, actual in outcomes[["date", "intent_id", "actual"]].itertuples(
        index=False, name=None
    ):
        content = (Path(directory) / f"{day}.json").read_bytes()
        if sha256(content).hexdigest() != seals[day]:
            raise ValueError("Forecast receipt mismatch")
        rec = json.loads(content)
        if (
            rec["date"] != day
            or rec["calendar_sha256"] != calendar_sha256
            or rec["parameters_sha256"] != parameters_sha256
            or rec["intent_id"] != identity
            or identity != f"NVDA/{day}/{rec['available_ns']}"
            or "actual" in rec
        ):
            raise ValueError("Unmatched forecast or outcome")
        stamp = pd.Timestamp(rec["available_ns"], unit="ns", tz="UTC").tz_convert(TZ)
        if stamp.date().isoformat() != day:
            raise ValueError("Disclosure timestamp outside session")
        if rec["status"] == "forecast":
            if (
                rec["resolution"] != "entry_intent"
                or rec["side"] not in (-1, 1)
                or rec["window_start_exclusive_ns"] != stamp.value - 300 * NS
                or rec["window_end_inclusive_ns"] != stamp.value - 60 * NS
                or not np.isfinite([rec["forecast"], rec["feature"], actual]).all()
                or not np.isclose(
                    rec["forecast"], shadow.predict(rec["feature"]), rtol=0, atol=1e-8
                )
            ):
                raise ValueError("Invalid outcome, predictor or coefficient")
            status = "paired"
        elif rec["status"] == "no_intent" and rec["resolution"] in (
            "no_breakout",
            "range_too_narrow",
            "acceptance_failed",
        ):
            if (
                rec["side"] is not None
                or rec["forecast"] is not None
                or rec["feature"] is not None
                or not pd.isna(actual)
            ):
                raise ValueError("Unexpected outcome or forecast on an idle day")
            status = "no_intent"
        else:
            raise ValueError("Exception in the forward study")
        joined.append(
            {
                "date": day,
                "status": status,
                "feature": rec["feature"],
                "forecast": rec["forecast"],
                "actual": actual,
            }
        )
    return shadow.final_score(pd.DataFrame(joined), dates)
