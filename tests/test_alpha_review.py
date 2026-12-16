"""Controlled fixtures never enter the historical signal or execution pipeline."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.stats import spearmanr
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from ai_hft.alpha.features import CFG
from ai_hft.alpha_review import choices, refits
from ai_hft.alpha_review.runner import FOLDER, sources
from ai_hft.liquidity.tape import file_signature


def inputs():
    days = pd.bdate_range("2026-04-01", "2026-11-20").strftime("%Y-%m-%d").tolist()
    gen = np.random.default_rng(10)
    a = pd.DataFrame(
        gen.normal(size=(len(days), len(choices.VARIABLES))), columns=choices.VARIABLES
    )
    a["date"] = days
    a["ret_1800"] = a.velocity * 2
    a["net_target"] = -a.queue_early + a.rv5 / 10
    a.loc[4:7, "peer_move"] = np.nan
    return a, days


def test_each_ridge_matches_individual_standardized_estimate():
    a, _ = inputs()
    cols = ["peer_move", "rv30", "queue_early"]
    train = a[cols].to_numpy()[:60]
    test = a[cols].to_numpy()[60:65].copy()
    test[0, 0] = np.nan
    target = a.net_target.to_numpy()[:60]
    predictions = choices.ridge_columns(train, target, test)
    rho = choices.rank_inputs(train, target)
    for k, v in enumerate(cols):
        med = np.nanmedian(train[:, k])
        u = np.nan_to_num(train[:, k], nan=med)[:, None]
        z = np.nan_to_num(test[:, k], nan=med)[:, None]
        scaler = StandardScaler().fit(u)
        estimator = Ridge(alpha=CFG["ridge_alpha"]).fit(scaler.transform(u), target)
        assert np.allclose(predictions[:, k], estimator.predict(scaler.transform(z)))
        assert rho[k] == pytest.approx(spearmanr(train[:, k], target, nan_policy="omit").statistic)


def test_validation_targets_and_embargo_never_select_or_resize_training_fits():
    a, days = inputs()
    base, picks = choices.monthly(a, days)
    assert picks.query("outcome=='net_target'").picked.eq("queue_early").all()
    assert picks.query("outcome=='ret_1800'").picked.eq("velocity").all()
    last = picks.embargo.iloc[0]
    changed = a.copy()
    changed.loc[a.date >= last, choices.LABELS] = 999999.0
    changed.loc[a.date == last, choices.VARIABLES] = -1e10
    altered, new = choices.monthly(changed, days)
    pd.testing.assert_frame_equal(picks.iloc[:2], new.iloc[:2])
    cols = [*choices.VARIABLES, "screen_then_fit", "benchmark"]
    mask = base.date.str.startswith("2026-08")
    pd.testing.assert_frame_equal(base.loc[mask, cols], altered.loc[mask, cols])


def test_weighted_refit_matches_integer_replication_and_preserves_idle_day_spacing():
    x, days = inputs()
    x = x.iloc[::2].reset_index(drop=True)
    m, cut, train, test = next(choices.folds(x, days))
    assert cut == max(d for d in days if d[:7] < m)
    w = np.ones(len(days))
    w[:6] = [2, 10, 3, 2, 4, 8]
    idx, pred, ref, slope = refits.refit_paths(x, days, np.vstack([w, w * 2]))
    assert idx[: len(test)].tolist() == test.tolist()
    assert np.allclose(pred[0], pred[1])
    assert np.allclose(slope[0], slope[1])
    training = w[pd.Index(days).get_indexer(x.date.iloc[train])]
    repeats = training.astype(int)
    duplicated = x.iloc[np.repeat(train, repeats)]
    u = duplicated.queue_early.to_numpy()[:, None]
    scaler = StandardScaler().fit(u)
    reg = Ridge(alpha=CFG["ridge_alpha"] * len(duplicated) / len(train))
    reg.fit(scaler.transform(u), duplicated.net_target)
    np.testing.assert_allclose(
        pred[0, : len(test)],
        reg.predict(scaler.transform(x.queue_early.iloc[test].to_numpy()[:, None])),
    )
    np.testing.assert_allclose(ref[0, : len(test)], duplicated.net_target.mean())
    with pytest.raises(ValueError, match="positive weights"):
        refits.refit_paths(x, days, np.zeros((1, len(days))))


def test_block_offsets_and_calendar_omission_never_relax_cutoff():
    data, days = inputs()
    w = refits.block_weights(len(days), 30, 5, 641)
    assert np.array_equal(w, refits.block_weights(len(days), 30, 5, 641))
    assert w.min() > 0
    for row in w:
        edges = np.flatnonzero(np.diff(row))
        assert (np.diff(edges) == 5).all()
    original = {m: t for m, t, _, _ in choices.folds(data, days)}
    for m, cut, train, test in choices.folds(data, days, "2026-08"):
        assert cut == original[m]
        assert all(data.date.iloc[train] < cut)
        assert not data.date.iloc[np.r_[train, test]].str.startswith("2026-08").any()
    with pytest.raises(ValueError, match="Degenerate"):
        refits.relative_skill(np.ones(10), np.ones(10), np.ones(10))


def test_review_public_artifacts_are_linked_and_do_not_change_the_original_question(
    archived_omissions,
):
    manifest = json.loads((FOLDER / "validation.json").read_text())
    assert manifest["source_sha256"] == sources()
    for f, expected in manifest["artifacts"].items():
        assert file_signature(f) == expected
    assert manifest["trading_decisions_added"] == 0
    original = pd.read_csv("results/alpha/tables/forecast_family.csv")
    key = "outcome=='net_target' and test=='pre_confirmation'"
    reference = original.query(key).iloc[0]
    all_results = pd.read_csv(FOLDER / "joint_errors.csv")
    assert all_results.groupby("block").size().eq(82).all()
    assert not all_results.duplicated(["block", "test", "outcome"]).any()
    row = all_results.query("test=='queue_early' and outcome=='net_target' and block==5").iloc[0]
    assert row.estimate == pytest.approx(reference.estimate)
    assert row.simul_low <= reference.simul_low < 0
    assert row.max_t_p >= reference.max_t_p
    assert row.max_t_p == pytest.approx(478 / 3001)
    assert not (all_results.simul_low > 0).any()
    screen = pd.read_csv(FOLDER / "screen_choices.csv")
    assert (screen.last_train < screen.embargo).all()
    assert screen.query("outcome=='net_target'").queue_early_rank.tolist() == [3, 3, 1, 1]
    z = pd.read_csv(FOLDER / "month_influence.csv")
    assert z.omitted.nunique() == 9
    costs = pd.read_csv(FOLDER / "repricing.csv")
    assert costs.query("actual_cost_case=='y05'").gain.iloc[0] == pytest.approx(reference.estimate)
    assert "configs/alpha/frozen_shadow.json" in archived_omissions
    assert not Path("configs/alpha/frozen_shadow.json").exists()
