"""Sales forecast: expected units per product for the next 7 days, with an honest accuracy check.

How it works (one model for all products):
  * One training row per product per day: the units sold that day (0 if none).
  * Features only use sales at least 7 days old, so a forecast up to 7 days ahead never needs a
    number we don't have yet: weekday, festival week, units sold 7 and 14 days earlier, and the
    daily average over days 7–13 and 7–34 before.
  * Short history (21–68 days): the 7–34 day average is left out, so features need only 14 days
    back, and the accuracy test uses as many whole weeks (up to 4) as leave a week to train on.
  * Model: gradient-boosted trees (scikit-learn HistGradientBoostingRegressor) with Poisson loss,
    which suits counts: predictions are never negative.
  * Accuracy: train without the last 28 days (fewer with a short history), forecast those days, add them up into 7-day totals per
    product (what the dashboard shows), and compare the error (WAPE = total absolute error / total
    units sold) with two simple baselines: "same weekday last week" and "the 28-day average".
    Single products on single days are mostly random, so weekly totals are the fair measure.
"""

import datetime as dt
import uuid
from dataclasses import dataclass

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.dates import festival_on, today_ist

HORIZON = 7
HOLDOUT = 28
LOOKBACK = 34  # the oldest day a feature reads, counted back from the day being forecast
SHORT_LOOKBACK = 14  # without the 7–34 day average
FULL_HISTORY = LOOKBACK + HOLDOUT + HORIZON  # 69 days: full features and a 4-week accuracy test
MIN_HISTORY = SHORT_LOOKBACK + HORIZON  # 21 days: short features and one week to learn from
FEATURES = ["weekday", "festival", "units_7_days_before", "units_14_days_before", "avg_days_7_to_13", "avg_days_7_to_34"]
LAG7 = 2  # column the "same weekday last week" baseline reuses


@dataclass
class ProductForecast:
    product_id: uuid.UUID
    name: str
    unit: str
    daily: list[float]  # expected units for each of the next 7 days
    next_7: float
    last_7: float  # units actually sold in the 7 days up to today


@dataclass
class Accuracy:
    holdout_days: int
    wape_model: float
    wape_last_week: float
    wape_average: float
    average_days: int  # the "average" baseline: 28-day average, or 7-day with a short history


@dataclass
class Forecast:
    today: dt.date
    days: list[dt.date]
    history_start: dt.date | None
    accuracy: Accuracy | None
    products: list[ProductForecast]
    message: str | None = None  # why there is no forecast


def _features(grid: np.ndarray, day: dt.date, t: int, full: bool = True) -> np.ndarray:
    """Feature rows for every product for day index t (needs grid up to t - 7 only)."""
    p = grid.shape[0]
    cols = [
        np.full(p, day.weekday()),
        np.full(p, 1.0 if festival_on(day) else 0.0),
        grid[:, t - 7],
        grid[:, t - 14],
        grid[:, t - 13 : t - 6].mean(axis=1),
    ]
    if full:
        cols.append(grid[:, t - LOOKBACK : t - 6].mean(axis=1))
    return np.column_stack(cols)


def _model(rows: int) -> HistGradientBoostingRegressor:
    # Kept small (few, large leaves): daily sales are noisy, and a bigger model learns the noise.
    # Leaf size grows with the data (40 for the demo shop's ~3,500 rows) so a small shop's weekly peak still fits.
    leaf = max(5, min(40, rows // 80))
    return HistGradientBoostingRegressor(
        loss="poisson", max_iter=100, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=leaf, random_state=0
    )


def _weekly_wape(pred: np.ndarray, actual: np.ndarray, products: int, holdout: int) -> float:
    """Error of 7-day totals per product; inputs are holdout rows ordered day by day, products within a day."""
    week = lambda v: v.reshape(holdout // HORIZON, HORIZON, products).sum(axis=1)  # noqa: E731
    return round(float(np.abs(week(pred) - week(actual)).sum() / actual.sum() * 100), 1)


def sales_forecast(db: Session, shop_id: uuid.UUID, today: dt.date | None = None) -> Forecast:
    # shortcut: trains on every request (about 4,000 rows, well under a second); cache per shop and day if shops grow large.
    today = today or today_ist()
    days = [today + dt.timedelta(days=h) for h in range(1, HORIZON + 1)]
    rows = db.execute(
        text("""
            SELECT p.id, p.name, p.unit, i.date, SUM(ii.qty) AS units
            FROM invoice_items ii
            JOIN invoices i ON i.id = ii.invoice_id
            JOIN products p ON p.id = ii.product_id AND p.shop_id = :shop
            WHERE ii.shop_id = :shop AND i.shop_id = :shop AND i.kind = 'sale' AND i.date <= :today
            GROUP BY p.id, p.name, p.unit, i.date
        """),
        {"shop": shop_id, "today": today},
    ).all()
    if not rows:
        return Forecast(today, days, None, None, [], "No product sales recorded yet.")

    start = min(r.date for r in rows)
    span = (today - start).days + 1
    if span < MIN_HISTORY:
        return Forecast(today, days, start, None, [], f"Needs at least {MIN_HISTORY} days of sales history; there are {span} so far.")

    products = sorted({(r.id, r.name, r.unit) for r in rows}, key=lambda x: x[1])
    index = {pid: i for i, (pid, _, _) in enumerate(products)}
    grid = np.zeros((len(products), span))  # units sold: product x day
    for r in rows:
        grid[index[r.id], (r.date - start).days] = float(r.units)

    full = span >= FULL_HISTORY
    lookback = LOOKBACK if full else SHORT_LOOKBACK
    # Whole weeks held out for the accuracy test, leaving at least a week to train on (0 = no test yet).
    holdout = HOLDOUT if full else min(HOLDOUT, (span - lookback - HORIZON) // HORIZON * HORIZON)
    avg_col, avg_days = (5, 28) if full else (4, 7)  # the "average" baseline reuses this feature

    # Training rows: every day that has a full feature window.
    ts = range(lookback, span)
    X = np.vstack([_features(grid, start + dt.timedelta(days=t), t, full) for t in ts])
    y = np.concatenate([grid[:, t] for t in ts])
    in_test = np.repeat([t >= span - holdout for t in ts], len(products))

    accuracy = None
    if holdout and y[in_test].sum() > 0:
        pred = _model(int((~in_test).sum())).fit(X[~in_test], y[~in_test]).predict(X[in_test])
        n = len(products)
        accuracy = Accuracy(
            holdout_days=holdout,
            wape_model=_weekly_wape(pred, y[in_test], n, holdout),
            wape_last_week=_weekly_wape(X[in_test][:, LAG7], y[in_test], n, holdout),
            wape_average=_weekly_wape(X[in_test][:, avg_col], y[in_test], n, holdout),
            average_days=avg_days,
        )

    model = _model(len(y)).fit(X, y)
    future = np.column_stack(
        [model.predict(_features(grid, day, span - 1 + h, full)) for h, day in enumerate(days, start=1)]
    )
    out = [
        ProductForecast(
            product_id=pid,
            name=name,
            unit=unit,
            daily=[round(float(v), 1) for v in future[i]],
            next_7=round(float(future[i].sum()), 1),
            last_7=round(float(grid[i, -HORIZON:].sum()), 1),
        )
        for i, (pid, name, unit) in enumerate(products)
    ]
    out.sort(key=lambda f: f.next_7, reverse=True)
    return Forecast(today, days, start, accuracy, out)
