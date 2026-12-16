"""음식점별 월간 리뷰 수와 리뷰 날짜 몰림을 집계한다."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, datetime
from statistics import median
from typing import Any

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from data.sql.db import get_engine


MONTHLY_REVIEW_SQL = """
WITH monthly AS (
    SELECT
        rv.place_id,
        date_trunc('month', rv.visit_date)::date AS month_start,
        COUNT(*) AS review_count,
        MAX(rv.place_name) AS review_place_name
    FROM naver.reviews AS rv
    WHERE rv.visit_date IS NOT NULL
      AND rv.place_id IS NOT NULL
    GROUP BY rv.place_id, date_trunc('month', rv.visit_date)::date
), bounded AS (
    SELECT
        place_id,
        month_start,
        review_count,
        review_place_name,
        MIN(month_start) OVER (PARTITION BY place_id) AS first_month,
        MAX(month_start) OVER (PARTITION BY place_id) AS last_month
    FROM monthly
)
SELECT
    b.place_id,
    COALESCE(r.place_name, b.review_place_name) AS restaurant_name,
    b.month_start,
    b.review_count,
    b.first_month,
    b.last_month
FROM bounded AS b
JOIN naver.restaurants AS r ON r.place_id = b.place_id
ORDER BY b.place_id, b.month_start;
"""
MONTHLY_REVIEW_BY_PLACE_SQL = MONTHLY_REVIEW_SQL.replace(
    "WHERE rv.visit_date IS NOT NULL",
    "WHERE rv.visit_date IS NOT NULL\n      AND rv.place_id = :place_id",
)


class RestaurantNotFoundError(LookupError):
    """Raised when the requested place_id is absent from naver.restaurants."""


def _month_string(value: Any) -> str:
    """Convert PostgreSQL date-like values into the public YYYY-MM format."""
    if isinstance(value, (date, datetime, pd.Timestamp)):
        return value.strftime("%Y-%m")
    return pd.Timestamp(value).strftime("%Y-%m")


def _month_starts(first_month: str, last_month: str) -> list[str]:
    return [stamp.strftime("%Y-%m") for stamp in pd.date_range(first_month, last_month, freq="MS")]


def build_monthly_review_spike_result(rows: Any) -> dict[str, Any]:
    """Build JSON-serializable restaurant results from aggregated SQL rows.

    The SQL result has one record per restaurant and month. Empty months are
    filled here so their zero counts participate in each restaurant's median.
    """
    if rows is None:
        frame = pd.DataFrame()
    elif isinstance(rows, pd.DataFrame):
        frame = rows.copy()
    else:
        frame = pd.DataFrame(rows)

    restaurants: list[dict[str, Any]] = []
    required = {"place_id", "month_start", "review_count", "first_month", "last_month"}
    if not frame.empty:
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"SQL 집계 결과에 필요한 컬럼이 없습니다: {sorted(missing)}")

        for place_id, group in frame.groupby("place_id", sort=True, dropna=True):
            group = group.sort_values("month_start", kind="stable")
            first_month = _month_string(group.iloc[0]["first_month"])
            last_month = _month_string(group.iloc[0]["last_month"])
            counts = {
                _month_string(row.month_start): int(row.review_count)
                for row in group.itertuples(index=False)
            }
            months = _month_starts(first_month, last_month)
            monthly_counts = [counts.get(month, 0) for month in months]

            # Median and threshold are calculated independently per restaurant,
            # including zero-filled months in the full date range.
            median_count = median(monthly_counts)
            threshold = median_count * 3
            candidates = [
                (month, count)
                for month, count in zip(months, monthly_counts)
                if count > threshold
            ]
            # Stable tie rule: higher count first, then earlier month first.
            selected = sorted(candidates, key=lambda item: (-item[1], item[0]))[:3]
            spike_months = [month for month, _ in selected]
            spike_set = set(spike_months)

            restaurant_name = group.iloc[0].get("restaurant_name")
            if pd.isna(restaurant_name):
                restaurant_name = None
            monthly_data = [
                {
                    # Frontend: month is the evenly spaced monthly X-axis value.
                    "month": month,
                    # Frontend: review_count is the bar height (Y-axis).
                    "review_count": count,
                    # Frontend: distinguish normal bars from highlighted TOP 3.
                    "is_spike": month in spike_set,
                    # Frontend: show the YYYY.MM label only for highlighted months.
                    "display_label": month.replace("-", ".") if month in spike_set else None,
                }
                for month, count in zip(months, monthly_counts)
            ]

            restaurants.append(
                {
                    "place_id": str(place_id),
                    "restaurant_name": None if restaurant_name is None else str(restaurant_name),
                    "date_range": {"start_month": first_month, "end_month": last_month},
                    # Frontend may use these values as reference/threshold metadata.
                    "median": median_count,
                    "threshold": threshold,
                    "spike_months": spike_months,
                    "monthly_data": monthly_data,
                }
            )

    return {"aggregation_level": "per_restaurant", "restaurants": restaurants}


def analyze_monthly_review_spikes(*, engine: Engine | None = None) -> dict[str, Any]:
    """Fetch monthly aggregates and analyze spikes for every restaurant.

    Only restaurant identifiers, names, months, and counts are read from the
    database; review text is never loaded. The default engine reuses the
    project's DATABASE_URL configuration through ``data.sql.db.get_engine``.
    """
    db_engine = engine or get_engine()
    try:
        with db_engine.connect() as connection:
            rows = pd.read_sql(text(MONTHLY_REVIEW_SQL), connection)
    except SQLAlchemyError as exc:
        raise RuntimeError("월별 리뷰 집계 중 DB 연결 또는 SQL 실행에 실패했습니다") from exc
    return build_monthly_review_spike_result(rows)


def analyze_monthly_review_spikes_for_place(
    place_id: str,
    *,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Analyze one restaurant, filtering monthly aggregation in PostgreSQL.

    Raises ``RestaurantNotFoundError`` only when the restaurant itself does not
    exist. An existing restaurant with no dated reviews returns an empty
    ``restaurants`` list, matching the full-analysis behavior for such data.
    """
    db_engine = engine or get_engine()
    try:
        with db_engine.connect() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM naver.restaurants WHERE place_id = :place_id"),
                {"place_id": str(place_id)},
            ).scalar_one_or_none()
            if exists is None:
                raise RestaurantNotFoundError(str(place_id))

            rows = pd.read_sql(
                text(MONTHLY_REVIEW_BY_PLACE_SQL),
                connection,
                params={"place_id": str(place_id)},
            )
    except SQLAlchemyError as exc:
        raise RuntimeError("월별 리뷰 집계 중 DB 연결 또는 SQL 실행에 실패했습니다") from exc
    return build_monthly_review_spike_result(rows)


def summarize_result(result: Mapping[str, Any]) -> dict[str, int]:
    """Return the requested compact execution metrics."""
    restaurants = result.get("restaurants", [])
    return {
        "restaurant_count": len(restaurants),
        "monthly_data_count": sum(len(item["monthly_data"]) for item in restaurants),
        "restaurants_with_spikes": sum(bool(item["spike_months"]) for item in restaurants),
        "spike_month_count": sum(len(item["spike_months"]) for item in restaurants),
    }


def main() -> None:
    result = analyze_monthly_review_spikes()
    print(json.dumps(summarize_result(result), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
