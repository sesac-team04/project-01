"""Pandas-based review trust signals."""

from __future__ import annotations

import pandas as pd

from scripts.visit_dates import add_visit_date_column

#방문일이 있는 리뷰 중 7일 구간에 최소 5건이 몰리고, 그 구간이 해당 매장 날짜 보유 리뷰의 30% 이상일 때 의심 신호를 표시
def analyze_date_bunching(
    reviews: pd.DataFrame,
    *,
    window_days: int = 7,
    min_window_reviews: int = 5,
    min_window_share: float = 0.30,
) -> pd.DataFrame:
    """Find per-place clusters of review visit dates.

    A place is flagged when at least ``min_window_reviews`` dated reviews fall
    within one ``window_days`` interval and those reviews account for at least
    ``min_window_share`` of that place's dated reviews. This is a screening
    signal only; it does not establish that reviews were manipulated.

    Required columns: ``place_id`` and either parsed ``visit_date`` or raw
    ``visit_date_raw``. ``collected_at`` is used to infer years for raw dates
    without a year. If ``review_key`` is present, duplicate keys are removed.
    The input frame is not modified.
    """
    if window_days < 1:
        raise ValueError("window_days must be at least 1")
    if min_window_reviews < 1:
        raise ValueError("min_window_reviews must be at least 1")
    if not 0 <= min_window_share <= 1:
        raise ValueError("min_window_share must be between 0 and 1")
    if "place_id" not in reviews.columns:
        raise ValueError("reviews DataFrame must contain 'place_id'")

    frame = reviews.copy()
    if "review_key" in frame.columns:
        frame = frame.drop_duplicates(subset=["review_key"], keep="first")

    if "visit_date" not in frame.columns:
        frame = add_visit_date_column(frame)
    else:
        frame["visit_date"] = pd.to_datetime(frame["visit_date"], errors="coerce")

    frame = frame.dropna(subset=["place_id"])
    output: list[dict[str, object]] = []
    interval = pd.Timedelta(days=window_days - 1)

    for place_id, group in frame.groupby("place_id", sort=False):
        dates = group["visit_date"].dropna().sort_values().reset_index(drop=True)
        total = len(dates)
        best_count = 0
        best_start: pd.Timestamp | pd.NaT = pd.NaT
        best_end: pd.Timestamp | pd.NaT = pd.NaT

        left = 0
        for right in range(total):
            while dates.iloc[right] - dates.iloc[left] > interval:
                left += 1
            count = right - left + 1
            if count > best_count:
                best_count = count
                best_start = dates.iloc[left]
                best_end = dates.iloc[right]

        share = best_count / total if total else 0.0
        flagged = (
            total > 0
            and best_count >= min_window_reviews
            and share >= min_window_share
        )
        output.append(
            {
                "place_id": place_id,
                "dated_review_count": total,
                "window_days": window_days,
                "cluster_review_count": best_count,
                "cluster_share": round(share, 4),
                "cluster_start": best_start,
                "cluster_end": best_end,
                "date_bunching_suspected": flagged,
            }
        )

    columns = [
        "place_id",
        "dated_review_count",
        "window_days",
        "cluster_review_count",
        "cluster_share",
        "cluster_start",
        "cluster_end",
        "date_bunching_suspected",
    ]
    result = pd.DataFrame(output, columns=columns)
    if not result.empty:
        result = result.sort_values(
            ["date_bunching_suspected", "cluster_share", "cluster_review_count"],
            ascending=[False, False, False],
            kind="stable",
        ).reset_index(drop=True)
    return result
