"""Identity isolation using a fictitious instrument only. No cross-sectional experiment."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest
from test_shadow_engine import DAY, LAG, T, Trace, event, model
from test_shadow_live import OfflineClient, mapping, quote, status
from test_shadow_models import make_rows

from ai_hft.shadow.common import NS, PRIMARY, Instrument, embargo, policy_id
from ai_hft.shadow.engine import Engine
from ai_hft.shadow.live import DatabentoAdapter, FeedError, Inbox, run_authorized, subscribe
from ai_hft.shadow.market import Book
from ai_hft.shadow.models import forecast, monthly, training_sample

OTHER = Instrument("FICT.A")


def fixture_engine(product):
    m = model()
    m.product = product
    return Engine(DAY, m, {**LAG, "instrument": product.key}, Trace(), product=product)


def test_instrument_identity_cannot_override_strategy_parameters():
    assert PRIMARY.key == "XNAS.ITCH/NVDA"
    with pytest.raises(TypeError):
        Instrument("FICT", stop_bps=999)
    with pytest.raises(FrozenInstanceError):
        OTHER.symbol = "X"
    for s in ("../OTHER", "A/B", "", "nvda"):
        with pytest.raises(ValueError):
            Instrument(s)
    with pytest.raises(ValueError):
        Instrument("OTHER", "unsupported")


def test_two_symbols_same_fixture_prefix_same_actions_isolated_orders():
    a, b = [fixture_engine(product) for product in (PRIMARY, OTHER)]
    for e in (a, b):
        for i in range(1, 1021):
            mid = 100 + 0.1 * ((i // 60) % 3) if i <= 900 else 100.3
            e.market(event(DAY.start + i * NS, mid)._replace(product=e.product))
        e.advance(T)
        e.market(event(T + 1, 100.3, action="T", size=2000)._replace(product=e.product))
        e.market(event(T + NS // 2, 100.3, ask=500)._replace(product=e.product))
        e.advance(T + NS)
    assert a.log.of("start")[0]["policy"] == b.log.of("start")[0]["policy"] == policy_id()
    assert a.log.of("decision") == b.log.of("decision")
    assert a.book is not b.book
    assert a.log.of("submitted") and b.log.of("submitted")
    ids = [{s["id"] for s in e.log.of("submitted")} for e in (a, b)]
    assert not ids[0] & ids[1]
    assert a.traders[0].debts is not b.traders[0].debts
    assert a.traders[0].net == b.traders[0].net
    with pytest.raises(ValueError, match="Cross-instrument"):
        a.traders[0].route(T + NS, b.book)
    with pytest.raises(ValueError, match="Cross-instrument"):
        a.market(event(T + 2 * NS)._replace(product=OTHER))
    assert not a._allowed(1) and b._allowed(1)
    with pytest.raises(ValueError, match="liquidity"):
        Book(OTHER).update(event(T))


def test_instrument_scoped_history_and_cache(tmp_path):
    rows = make_rows()
    alt = {day: {**row, "instrument": OTHER.key} for day, row in rows.items()}
    with pytest.raises(ValueError, match="impact history"):
        forecast(alt, "2026-08-03")
    with pytest.raises(ValueError, match="model history"):
        training_sample(rows, "2026-08", product=OTHER)
    a = monthly(rows, "2026-08", tmp_path)
    b = monthly(alt, "2026-08", tmp_path, product=OTHER)
    assert a.train_hash != b.train_hash and a.version != b.version
    assert (tmp_path / PRIMARY.partition / "2026-08/model.json").exists()
    assert (tmp_path / OTHER.partition / "2026-08/model.json").exists()
    with pytest.raises(ValueError, match="Cross-instrument"):
        Engine(DAY, b, LAG, Trace())
    with pytest.raises(ValueError, match="Cross-instrument"):
        Engine(DAY, a, forecast(alt, DAY.day, product=OTHER), Trace())
    a.last = embargo(a.month)
    with pytest.raises(ValueError, match="monthly"):
        Engine(DAY, a, LAG, Trace())


def test_adapter_maps_by_symbol_and_venue_and_live_gate_stays_nvda_only(tmp_path):
    e = fixture_engine(OTHER)
    stub = OfflineClient()
    subscribe(stub, Inbox(1), None, DAY, OTHER)
    assert all(k["symbols"] == ["FICT.A"] for k in stub.calls)
    a = DatabentoAdapter(e)
    t = DAY.start - NS
    a.inbound(mapping(t, "FICT.A"), t + 1, t + 3)
    a.inbound(status(t + 10), t + 15, t + 19)
    a.inbound(quote(DAY.start), DAY.start + 10, DAY.start + 12)
    assert e.book.product == OTHER and e.seen == 1
    with pytest.raises(FeedError):
        a.inbound(mapping(DAY.start, PRIMARY.symbol), DAY.start + 40, DAY.start + 42)
    with pytest.raises(PermissionError, match="primary instrument"):
        run_authorized(e, tmp_path, tmp_path / "unused", authorized=True)
