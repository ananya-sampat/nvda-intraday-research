# Recording a forecast before seeing its outcome

The [frozen protocol](PROSPECTIVE_PROTOCOL.md) tests whether one depth measure helps predict simulated profit per entry dollar. This [implementation](../../src/ai_hft/alpha_forward.py) makes a decision from a sequence of quotes, records it once and allows a single complete-calendar comparison. It has no broker connection, data downloader, fitting step or allocation rule. The prospective study has **not begun**.

## What the historical test can establish

The [historical audit](../../scripts/audit_alpha_prefixes.py) used each archived decision time solely to stop the quote reader. On no-break days it stopped at 11:30 New York time. The decision function received eight quote fields and a clock. It independently found the first crossing, direction and confirmation without using the archived outcome. Removing the final minute left the function waiting on every date.

| Historical check | Observed result |
|---|---:|
| Sessions and one-second endpoints examined | 163 and 298,080 |
| Confirmed breaks, failed confirmations, no crossing | 120, 38, 5 |
| Valid depth observations across accepted decisions | 28,800 of 28,800 |
| Largest absolute feature discrepancy | Less than $2.1 \times 10^{-13}$ bp |
| Prior-session volume and volatility forecast pairs matched | 158 of 158 |

Let $m=(a+b)/2$ and $p^*=(a q_b+b q_a)/(q_b+q_a)$ for ask and bid prices $a,b$ and sizes $q_a,q_b$. The independent calculation takes the mean of $10^4s(p^*-m)/m$ over the 240 seconds ending at the break, with $s$ the confirmed side. This equals signed half-spread times relative depth imbalance in basis points. Quotes in the confirmation minute influence the acceptance decision but cannot revise the predictor.

A separate pass computed daily realized volatility from one-second midpoint log changes and summed Nasdaq trade volume. It checked the saved forecast **before** adding each current day to the trailing 20-session history. The first five dates lacked the required history and remained unscored. See the [aggregate audit and hashes](../../results/alpha/review/prefix_audit.json). Both checks concern historical timing. Neither measures performance on fresh data.

## Enrollment and daily records

A custodian must attest to the official schedule, the enrollment time and the fact that outcomes have never been examined. Pre-register the first 252 consecutive exchange-scheduled full sessions strictly after both enrollment and 12 December 2026. Reserve the preceding 20 sessions solely for warming up the daily inputs. Keep calendar, commit, code and parameter digests with the custodian as specified in the protocol. The calendar digest covers the ordered ASCII ISO dates, one per line including a final LF. For example, given an independently approved `calendar` list at enrollment, calculate and register the following values.

```python
from hashlib import sha256
from pathlib import Path
from ai_hft import alpha_forward as forward

parameters_sha256 = sha256(Path("configs/alpha/frozen_shadow.json").read_bytes()).hexdigest()
calendar_sha256 = forward.calendar_hash(calendar)
directory = Path("results/alpha/private/prospective/receipts")
```

On each enrolled day an authorized receiver supplies only the quote history through the current completed minute. Use the [existing sampling convention](FEATURES.md) and a timezone-aware, one-second index starting at 09:30:01 New York time. Supply exactly `forward.COLUMNS`, consisting of availability, event and receipt timestamps, explicit validity, bid and ask prices, and their displayed sizes. The feed must establish that these are the latest observable updates. The adapter checks timing, quote age, grid continuity and valid book values. Do not pass a session file containing later observations or outcomes.

Start at minute 15 and advance one completed minute at a time, up to minute 120. A first break at minute 120 needs minute 121. Use the independently preserved hashes on every call. Stop at the first record, including an idle decision.

```python
record = forward.payload(prefix, calendar, parameters_sha256, calendar_sha256)
if record is not None:
    digest = forward.write_once(directory, record)
```

Each receipt contains an input hash and an identifier of the form `NVDA/YYYY-MM-DD/available_ns`. The writer creates `YYYY-MM-DD.json` exclusively. Have the custodian timestamp and retain the returned SHA-256 digest by ISO date before releasing outcomes. A file on a writable disk does not establish immutable custody. Keep any outage, missing confirmation observation, unsupported fill or malformed record in a separate exception log. Do not treat an error as an idle day or replace a date.

## One final comparison

An independent outcome process supplies `outcomes` with exactly `date`, `intent_id` and `actual`, in the enrolled order. Use the matching receipt identifier even on idle days. For a forecast, `actual` is the five-minute simulated net result after the fixed daily impact charge at $Y=0.5$, in basis points of realized entry notional. Idle days require a missing outcome. The outcome process must verify the router, lagged inputs and cash accounting separately. The adapter checks record integrity but cannot establish the economic provenance of a supplied number.

Only at the end, retrieve the independent digest mapping `seals` and run the following call once.

```python
result = forward.sealed_score(
    directory, calendar, parameters_sha256, calendar_sha256, seals, outcomes
)
```

The [scorer](../../src/ai_hft/alpha/shadow.py) requires at least 150 paired opportunities, including 60 in each consecutive half. Missing coverage cannot support a positive conclusion. The fifth percentile of the five-session block bootstrap gain and both half-sample gains must each exceed zero. A successful result would justify a separate trading study on subsequent unseen dates. It would not establish investable profit.
