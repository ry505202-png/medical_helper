"""Vectorized demand forecasting and stockout risk scoring for MediSync.

Implements Core Feature 1 (Predictive Stockout) using vectorized Holt-Winters
triple exponential smoothing (additive weekly seasonality, damped trend) with
a moving-average fallback when observed history is shorter than 14 days.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

import numpy as np
import numpy.typing as npt
import pandas as pd
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.cache import TTLCache
from app.models.consumption import ConsumptionHistory
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.schemas.forecast import RiskLevel, StockoutRiskItem

SEASON_LENGTH: Final[int] = 7
MIN_HOLT_WINTERS_DAYS: Final[int] = 14
FORECAST_HORIZON_DAYS: Final[int] = 7
Z_90: Final[float] = 1.2815515655446004

_DEFAULT_ALPHA: Final[float] = 0.15
_DEFAULT_BETA: Final[float] = 0.01
_DEFAULT_GAMMA: Final[float] = 0.60
_DEFAULT_PHI: Final[float] = 0.75

_FORECAST_CACHE: TTLCache[list[StockoutRiskItem]] = TTLCache(ttl_seconds=300, max_entries=32)


@dataclass(frozen=True, slots=True)
class BacktestMetrics:
    """Evaluation summary from rolling/holdout backtesting on simulated demand.

    Attributes:
        holt_winters_mape_pct: Mean absolute percentage error (%) for Holt-Winters.
        moving_average_mape_pct: Mean absolute percentage error (%) for 14-day MA baseline.
        holt_winters_wape_pct: Weighted absolute percentage error (%) for Holt-Winters.
        holt_winters_mae: Mean absolute error (units/day) for Holt-Winters.
        series_evaluated: Number of facility-medicine series evaluated.
        holdout_days: Number of holdout days evaluated per series.
    """

    holt_winters_mape_pct: float
    moving_average_mape_pct: float
    holt_winters_wape_pct: float
    holt_winters_mae: float
    series_evaluated: int
    holdout_days: int


def clear_forecast_cache() -> None:
    """Clear all cached stockout forecast results."""
    _FORECAST_CACHE.clear()


def classify_risk_level(days_until_stockout: float | None) -> RiskLevel:
    """Classify stockout urgency tier from projected days until stockout.

    Args:
        days_until_stockout: Projected days remaining, or None for zero consumption.

    Returns:
        Risk tier: CRITICAL (<7d), HIGH (<14d), MEDIUM (<30d), or LOW (>=30d / None).
    """
    if days_until_stockout is None:
        return "LOW"
    if days_until_stockout < 7.0:
        return "CRITICAL"
    if days_until_stockout < 14.0:
        return "HIGH"
    if days_until_stockout < 30.0:
        return "MEDIUM"
    return "LOW"


def _compute_db_fingerprint(session: Session) -> str:
    """Return a compact database state signature in 4 scalar aggregate queries."""
    fac_count = session.execute(select(func.count(Facility.id))).scalar_one()
    med_count = session.execute(select(func.count(Medicine.id))).scalar_one()
    batch_stats = session.execute(
        select(
            func.count(InventoryBatch.id),
            func.coalesce(func.sum(InventoryBatch.quantity_on_hand), 0),
            func.max(InventoryBatch.updated_at),
        )
    ).one()
    cons_stats = session.execute(
        select(
            func.max(ConsumptionHistory.id),
            func.max(ConsumptionHistory.usage_date),
        )
    ).one()
    return (
        f"f={fac_count}|m={med_count}|"
        f"b={batch_stats[0]}:{batch_stats[1]}:{batch_stats[2]}|"
        f"c={cons_stats[0]}:{cons_stats[1]}"
    )


def _load_pair_inventory_frame(
    session: Session,
    as_of_date: date,
) -> pd.DataFrame:
    """Load active facility-medicine pairs with usable and expired stock totals."""
    fac_rows = session.execute(
        select(Facility.id, Facility.code, Facility.name)
        .where(Facility.is_active.is_(True))
        .order_by(Facility.id.asc())
    ).all()
    med_rows = session.execute(
        select(Medicine.id, Medicine.sku, Medicine.name).order_by(Medicine.id.asc())
    ).all()

    if not fac_rows or not med_rows:
        return pd.DataFrame(
            columns=[
                "facility_id",
                "facility_code",
                "facility_name",
                "medicine_id",
                "medicine_sku",
                "medicine_name",
                "usable_stock",
                "expired_stock",
            ]
        )

    fac_df = pd.DataFrame(fac_rows, columns=["facility_id", "facility_code", "facility_name"])
    med_df = pd.DataFrame(med_rows, columns=["medicine_id", "medicine_sku", "medicine_name"])
    pairs_df = fac_df.merge(med_df, how="cross")

    usable_expr = func.coalesce(
        func.sum(
            case(
                (InventoryBatch.expiry_date >= as_of_date, InventoryBatch.quantity_on_hand),
                else_=0,
            )
        ),
        0,
    )
    expired_expr = func.coalesce(
        func.sum(
            case(
                (InventoryBatch.expiry_date < as_of_date, InventoryBatch.quantity_on_hand),
                else_=0,
            )
        ),
        0,
    )
    stock_rows = session.execute(
        select(
            InventoryBatch.facility_id,
            InventoryBatch.medicine_id,
            usable_expr.label("usable_stock"),
            expired_expr.label("expired_stock"),
        ).group_by(InventoryBatch.facility_id, InventoryBatch.medicine_id)
    ).all()

    if stock_rows:
        stock_df = pd.DataFrame(
            stock_rows,
            columns=["facility_id", "medicine_id", "usable_stock", "expired_stock"],
        )
        pairs_df = pairs_df.merge(stock_df, on=["facility_id", "medicine_id"], how="left")
    else:
        pairs_df["usable_stock"] = 0
        pairs_df["expired_stock"] = 0

    pairs_df["usable_stock"] = pairs_df["usable_stock"].fillna(0).astype(np.int64)
    pairs_df["expired_stock"] = pairs_df["expired_stock"].fillna(0).astype(np.int64)
    return pairs_df


def _load_consumption_frame(session: Session, as_of_date: date) -> pd.DataFrame:
    """Load historical daily consumption records up to as_of_date in one query."""
    rows = session.execute(
        select(
            ConsumptionHistory.facility_id,
            ConsumptionHistory.medicine_id,
            ConsumptionHistory.usage_date,
            ConsumptionHistory.quantity_consumed,
        )
        .where(ConsumptionHistory.usage_date <= as_of_date)
        .order_by(ConsumptionHistory.usage_date.asc())
    ).all()
    if not rows:
        return pd.DataFrame(
            columns=["facility_id", "medicine_id", "usage_date", "quantity_consumed"]
        )
    return pd.DataFrame(
        rows,
        columns=["facility_id", "medicine_id", "usage_date", "quantity_consumed"],
    )


def _holt_winters_batch(
    matrix: npt.NDArray[np.float64],
    start_indices: npt.NDArray[np.int64],
    alpha: float = _DEFAULT_ALPHA,
    beta: float = _DEFAULT_BETA,
    gamma: float = _DEFAULT_GAMMA,
    phi: float = _DEFAULT_PHI,
    horizon: int = FORECAST_HORIZON_DAYS,
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    """Run vectorized damped additive Holt-Winters across N series in parallel.

    Args:
        matrix: Dense array of shape (N, T) with observed daily quantities.
        start_indices: First observed column index for each series (T - start >= 14).
        alpha: Level smoothing parameter.
        beta: Trend smoothing parameter.
        gamma: Seasonal smoothing parameter.
        phi: Trend damping factor in (0, 1].
        horizon: Forecast horizon in days for computing expected daily rate.

    Returns:
        Tuple of (forecast_daily_rate, residual_std) arrays of shape (N,).
    """
    n_series, n_days = matrix.shape
    row_idx = np.arange(n_series, dtype=np.int64)

    # Initialize level, damped trend, and zero-centered weekly seasonals from first 14 days.
    first_week_cols = start_indices[:, np.newaxis] + np.arange(SEASON_LENGTH)[np.newaxis, :]
    second_week_cols = first_week_cols + SEASON_LENGTH

    week1 = matrix[row_idx[:, np.newaxis], first_week_cols]
    week2 = matrix[row_idx[:, np.newaxis], second_week_cols]

    mean1 = week1.mean(axis=1)
    mean2 = week2.mean(axis=1)
    level = mean1.copy()
    raw_trend = (mean2 - mean1) / float(SEASON_LENGTH)
    trend_cap = 0.2 * np.maximum(mean1, 0.1)
    trend = np.clip(raw_trend, -trend_cap, trend_cap)

    two_week_avg = 0.5 * (week1 + week2)
    season = two_week_avg - level[:, np.newaxis]
    season -= season.mean(axis=1, keepdims=True)

    fitted = np.full((n_series, n_days), np.nan, dtype=np.float64)

    for t in range(n_days):
        active = t >= start_indices
        if not np.any(active):
            continue
        m_idx = t % SEASON_LENGTH
        l_act = level[active]
        b_act = trend[active]
        s_act = season[active, m_idx]
        y_act = matrix[active, t]

        y_hat = np.maximum(0.0, l_act + phi * b_act + s_act)
        fitted[active, t] = y_hat

        err = y_act - y_hat
        new_level = np.maximum(0.0, l_act + phi * b_act + alpha * err)
        new_trend = beta * (new_level - l_act) + (1.0 - beta) * phi * b_act
        new_season = s_act + gamma * (y_act - l_act - phi * b_act - s_act)

        level[active] = new_level
        trend[active] = new_trend
        season[active, m_idx] = new_season

    # Average forecast across one full horizon cycle (h=1..horizon).
    horizon_forecasts = np.zeros((n_series, horizon), dtype=np.float64)
    damped_sum = 0.0
    for h in range(1, horizon + 1):
        damped_sum += phi**h
        m_idx = (n_days + h - 1) % SEASON_LENGTH
        horizon_forecasts[:, h - 1] = np.maximum(0.0, level + damped_sum * trend + season[:, m_idx])

    daily_rate = horizon_forecasts.mean(axis=1)

    # Zero-demand guard: if a series is entirely zero, force exact 0.0 rate & sigma.
    observed_mask = np.arange(n_days)[np.newaxis, :] >= start_indices[:, np.newaxis]
    total_observed = np.where(observed_mask, matrix, 0.0).sum(axis=1)
    zero_mask = total_observed <= 0.0
    daily_rate = np.where(zero_mask, 0.0, daily_rate)

    residuals = matrix - fitted
    residual_std = np.nanstd(residuals, axis=1)
    residual_std = np.where(np.isnan(residual_std), 0.0, residual_std)
    residual_std = np.where(zero_mask, 0.0, residual_std)
    return daily_rate, residual_std


def compute_forecasts_frame(
    pairs_df: pd.DataFrame,
    consumption_df: pd.DataFrame,
    as_of_date: date,
) -> pd.DataFrame:
    """Compute vectorized demand forecasts, confidence intervals, and stockout risks.

    Args:
        pairs_df: Facility-medicine inventory DataFrame.
        consumption_df: Historical daily consumption DataFrame.
        as_of_date: Anchor date for stockout horizon calculations.

    Returns:
        DataFrame containing forecast, P10/P90 bounds, days_until_stockout, and risk_level.
    """
    if pairs_df.empty:
        return pd.DataFrame(
            columns=[
                "facility_id",
                "facility_code",
                "facility_name",
                "medicine_id",
                "medicine_sku",
                "medicine_name",
                "usable_stock",
                "expired_stock",
                "forecast_daily_demand",
                "demand_p10",
                "demand_p90",
                "days_until_stockout",
                "days_until_stockout_p10",
                "days_until_stockout_p90",
                "stockout_date",
                "risk_level",
                "forecast_method",
                "history_days",
            ]
        )

    result = pairs_df.copy()
    result["forecast_daily_demand"] = 0.0
    result["residual_std"] = 0.0
    result["forecast_method"] = "moving_average"
    result["history_days"] = 0

    if not consumption_df.empty:
        cons = consumption_df.copy()
        cons["usage_date"] = pd.to_datetime(cons["usage_date"])
        stats = cons.groupby(["facility_id", "medicine_id"], as_index=False).agg(
            history_days=("usage_date", "count"),
            mean_demand=("quantity_consumed", "mean"),
            std_demand=("quantity_consumed", "std"),
            min_date=("usage_date", "min"),
        )
        result = result.merge(
            stats,
            on=["facility_id", "medicine_id"],
            how="left",
            suffixes=("", "_s"),
        )
        result["history_days"] = result["history_days_s"].fillna(0).astype(np.int64)
        result.drop(columns=["history_days_s"], inplace=True)

        # Short-history moving-average baseline (applies to 0 < history_days < 14).
        ma_mask = (result["history_days"] > 0) & (result["history_days"] < MIN_HOLT_WINTERS_DAYS)
        if ma_mask.any():
            ma_mean = np.maximum(0.0, result.loc[ma_mask, "mean_demand"].fillna(0.0).to_numpy())
            ma_std = result.loc[ma_mask, "std_demand"].fillna(0.0).to_numpy()
            fallback_std = np.where(
                ma_std > 0.0,
                ma_std,
                np.where(ma_mean > 0.0, 0.25 * ma_mean, 0.0),
            )
            result.loc[ma_mask, "forecast_daily_demand"] = ma_mean
            result.loc[ma_mask, "residual_std"] = fallback_std
            result.loc[ma_mask, "forecast_method"] = "moving_average"

        # Holt-Winters for all pairs with >= 14 observed days.
        hw_mask = result["history_days"] >= MIN_HOLT_WINTERS_DAYS
        if hw_mask.any():
            hw_keys = result.loc[hw_mask, ["facility_id", "medicine_id", "min_date"]]
            hw_cons = cons.merge(
                hw_keys[["facility_id", "medicine_id"]],
                on=["facility_id", "medicine_id"],
                how="inner",
            )
            global_min = hw_cons["usage_date"].min()
            full_dates = pd.date_range(start=global_min, end=pd.Timestamp(as_of_date), freq="D")

            pivot = hw_cons.pivot_table(
                index=["facility_id", "medicine_id"],
                columns="usage_date",
                values="quantity_consumed",
                aggfunc="sum",
                fill_value=0.0,
            ).reindex(columns=full_dates, fill_value=0.0)
            ordered_index = pd.MultiIndex.from_frame(hw_keys[["facility_id", "medicine_id"]])
            pivot = pivot.reindex(ordered_index, fill_value=0.0)

            start_offsets = (hw_keys["min_date"] - global_min).dt.days.to_numpy(dtype=np.int64)
            max_valid_start = max(0, len(full_dates) - MIN_HOLT_WINTERS_DAYS)
            start_offsets = np.clip(start_offsets, 0, max_valid_start)

            hw_rate, hw_std = _holt_winters_batch(
                pivot.to_numpy(dtype=np.float64),
                start_offsets,
            )
            result.loc[hw_mask, "forecast_daily_demand"] = hw_rate
            result.loc[hw_mask, "residual_std"] = hw_std
            result.loc[hw_mask, "forecast_method"] = "holt_winters"

        result.drop(columns=["mean_demand", "std_demand", "min_date"], inplace=True)

    demand = np.round(result["forecast_daily_demand"].to_numpy(dtype=np.float64), 4)
    sigma = result["residual_std"].to_numpy(dtype=np.float64)
    sigma = np.where(demand <= 0.0, 0.0, np.maximum(sigma, 0.05 * demand))

    demand_p10 = np.round(np.maximum(0.0, demand - Z_90 * sigma), 4)
    demand_p90 = np.round(np.maximum(demand_p10, demand + Z_90 * sigma), 4)
    usable = result["usable_stock"].to_numpy(dtype=np.float64)
    safe_demand = np.where(demand > 0.0, demand, 1.0)
    days_point = np.where(demand > 0.0, np.round(usable / safe_demand, 2), np.nan)
    days_p10 = np.where(
        demand_p90 > 0.0,
        np.round(usable / np.where(demand_p90 > 0.0, demand_p90, 1.0), 2),
        np.nan,
    )
    days_p90 = np.where(
        demand_p10 > 0.0,
        np.round(usable / np.where(demand_p10 > 0.0, demand_p10, 1.0), 2),
        np.nan,
    )

    result["forecast_daily_demand"] = demand
    result["demand_p10"] = demand_p10
    result["demand_p90"] = demand_p90
    result["days_until_stockout"] = days_point
    result["days_until_stockout_p10"] = days_p10
    result["days_until_stockout_p90"] = days_p90
    result["stockout_date"] = [
        None if np.isnan(val) else as_of_date + timedelta(days=int(math.floor(val)))
        for val in days_point
    ]
    result["risk_level"] = [
        classify_risk_level(None if np.isnan(val) else float(val)) for val in days_point
    ]
    result.drop(columns=["residual_std"], inplace=True)
    return result


def get_stockout_risks(
    session: Session,
    as_of_date: date | None = None,
    use_cache: bool = True,
) -> list[StockoutRiskItem]:
    """Compute or retrieve cached stockout risks for all active facility-medicine pairs.

    Args:
        session: Active SQLAlchemy Session.
        as_of_date: Optional reference date (defaults to date.today()).
        use_cache: Whether to consult and populate the TTL forecast cache.

    Returns:
        List of StockoutRiskItem sorted by urgency (days_until_stockout ascending).
    """
    anchor_date = as_of_date or date.today()
    fingerprint = _compute_db_fingerprint(session)
    cache_key = f"{anchor_date.isoformat()}:{fingerprint}"

    if use_cache:
        cached = _FORECAST_CACHE.get(cache_key)
        if cached is not None:
            return cached

    pairs_df = _load_pair_inventory_frame(session, anchor_date)
    consumption_df = _load_consumption_frame(session, anchor_date)
    forecast_df = compute_forecasts_frame(pairs_df, consumption_df, anchor_date)

    if forecast_df.empty:
        items: list[StockoutRiskItem] = []
    else:
        forecast_df = forecast_df.sort_values(
            by=["days_until_stockout", "facility_code", "medicine_sku"],
            ascending=[True, True, True],
            na_position="last",
        )
        items = [
            StockoutRiskItem(
                facility_id=int(f_id),
                facility_code=str(f_code),
                facility_name=str(f_name),
                medicine_id=int(m_id),
                medicine_sku=str(m_sku),
                medicine_name=str(m_name),
                usable_stock=int(u_stock),
                expired_stock=int(e_stock),
                forecast_daily_demand=float(f_demand),
                demand_p10=float(p10),
                demand_p90=float(p90),
                days_until_stockout=None if pd.isna(d_out) else float(d_out),
                days_until_stockout_p10=None if pd.isna(d_p10) else float(d_p10),
                days_until_stockout_p90=None if pd.isna(d_p90) else float(d_p90),
                stockout_date=s_date,
                risk_level=r_lvl,
                forecast_method=f_meth,
                history_days=int(h_days),
            )
            for (
                f_id,
                f_code,
                f_name,
                m_id,
                m_sku,
                m_name,
                u_stock,
                e_stock,
                f_demand,
                p10,
                p90,
                d_out,
                d_p10,
                d_p90,
                s_date,
                r_lvl,
                f_meth,
                h_days,
            ) in zip(
                forecast_df["facility_id"].tolist(),
                forecast_df["facility_code"].tolist(),
                forecast_df["facility_name"].tolist(),
                forecast_df["medicine_id"].tolist(),
                forecast_df["medicine_sku"].tolist(),
                forecast_df["medicine_name"].tolist(),
                forecast_df["usable_stock"].tolist(),
                forecast_df["expired_stock"].tolist(),
                forecast_df["forecast_daily_demand"].tolist(),
                forecast_df["demand_p10"].tolist(),
                forecast_df["demand_p90"].tolist(),
                forecast_df["days_until_stockout"].tolist(),
                forecast_df["days_until_stockout_p10"].tolist(),
                forecast_df["days_until_stockout_p90"].tolist(),
                forecast_df["stockout_date"].tolist(),
                forecast_df["risk_level"].tolist(),
                forecast_df["forecast_method"].tolist(),
                forecast_df["history_days"].tolist(),
                strict=True,
            )
        ]

    if use_cache:
        _FORECAST_CACHE.set(cache_key, items)
    return items


def filter_stockout_risks(
    items: list[StockoutRiskItem],
    facility: str | None = None,
    medicine: str | None = None,
    risk_level: RiskLevel | None = None,
) -> list[StockoutRiskItem]:
    """Filter stockout risk items by facility code/id, medicine SKU/id, and risk level.

    Args:
        items: Full list of StockoutRiskItem records.
        facility: Optional facility code (e.g., FAC-A) or numeric ID string.
        medicine: Optional medicine SKU (e.g., MED-X) or numeric ID string.
        risk_level: Optional risk level filter.

    Returns:
        Filtered list preserving original sort order.
    """
    filtered = items
    if facility is not None:
        fac_norm = facility.strip().upper()
        filtered = [
            item
            for item in filtered
            if item.facility_code.upper() == fac_norm or str(item.facility_id) == facility.strip()
        ]
    if medicine is not None:
        med_norm = medicine.strip().upper()
        filtered = [
            item
            for item in filtered
            if item.medicine_sku.upper() == med_norm or str(item.medicine_id) == medicine.strip()
        ]
    if risk_level is not None:
        filtered = [item for item in filtered if item.risk_level == risk_level]
    return filtered


def evaluate_backtest_mape(
    consumption_df: pd.DataFrame,
    holdout_days: int = 28,
    train_end_offset_days: int = 28,
) -> BacktestMetrics:
    """Evaluate 7-day rolling forecast MAPE on simulated consumption history.

    Trains on history ending `train_end_offset_days + holdout_days` before the
    final date (skipping any trailing calibrated golden window) and evaluates
    weekly-horizon forecasts over the `holdout_days` window against a 14-day
    moving-average baseline.

    Args:
        consumption_df: Full daily consumption DataFrame.
        holdout_days: Number of evaluation days in the backtest window.
        train_end_offset_days: Trailing days excluded from the end (e.g. golden override).

    Returns:
        BacktestMetrics containing MAPE, WAPE, MAE, and baseline comparison.
    """
    if consumption_df.empty:
        return BacktestMetrics(0.0, 0.0, 0.0, 0.0, 0, 0)

    cons = consumption_df.copy()
    cons["usage_date"] = pd.to_datetime(cons["usage_date"])
    pivot = cons.pivot_table(
        index=["facility_id", "medicine_id"],
        columns="usage_date",
        values="quantity_consumed",
        aggfunc="sum",
        fill_value=0.0,
    ).sort_index(axis=1)

    total_cols = pivot.shape[1]
    usable_cols = total_cols - train_end_offset_days
    if usable_cols < MIN_HOLT_WINTERS_DAYS + holdout_days:
        return BacktestMetrics(0.0, 0.0, 0.0, 0.0, 0, 0)

    matrix = pivot.iloc[:, :usable_cols].to_numpy(dtype=np.float64)
    n_series = matrix.shape[0]
    train_end = usable_cols - holdout_days

    hw_preds: list[npt.NDArray[np.float64]] = []
    ma_preds: list[npt.NDArray[np.float64]] = []
    actuals: list[npt.NDArray[np.float64]] = []

    step = FORECAST_HORIZON_DAYS
    for cutoff in range(train_end, usable_cols - step + 1, step):
        sub_matrix = matrix[:, :cutoff]
        starts = np.zeros(n_series, dtype=np.int64)
        hw_rate, _ = _holt_winters_batch(sub_matrix, starts, horizon=step)
        ma_rate = sub_matrix[:, -14:].mean(axis=1)
        actual_week_rate = matrix[:, cutoff : cutoff + step].mean(axis=1)

        hw_preds.append(hw_rate)
        ma_preds.append(ma_rate)
        actuals.append(actual_week_rate)

    if not actuals:
        return BacktestMetrics(0.0, 0.0, 0.0, 0.0, 0, 0)

    pred_hw = np.concatenate(hw_preds)
    pred_ma = np.concatenate(ma_preds)
    act = np.concatenate(actuals)

    nonzero = act > 0.0
    if not np.any(nonzero):
        return BacktestMetrics(0.0, 0.0, 0.0, 0.0, n_series, holdout_days)

    hw_mape = float(np.mean(np.abs(act[nonzero] - pred_hw[nonzero]) / act[nonzero]) * 100.0)
    ma_mape = float(np.mean(np.abs(act[nonzero] - pred_ma[nonzero]) / act[nonzero]) * 100.0)
    total_act = float(np.sum(act))
    hw_wape = float(np.sum(np.abs(act - pred_hw)) / total_act * 100.0) if total_act > 0 else 0.0
    hw_mae = float(np.mean(np.abs(act - pred_hw)))

    return BacktestMetrics(
        holt_winters_mape_pct=round(hw_mape, 2),
        moving_average_mape_pct=round(ma_mape, 2),
        holt_winters_wape_pct=round(hw_wape, 2),
        holt_winters_mae=round(hw_mae, 3),
        series_evaluated=n_series,
        holdout_days=holdout_days,
    )
