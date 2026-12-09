"""리뷰 신호에 쓸 기준값과 날짜 몰림 계산."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from scripts.visit_dates import add_visit_date_column


@dataclass(frozen=True)
class ReviewTrustThresholds:
    """신호를 조정할 때 바꿀 기준값 모음."""
#기본값은 날짜 몰림이 7일 안에 5건 이상이면서 날짜가 있는 리뷰의 30% 이상, 유사 문장은 유사도 0.75 이상
    date_window_days: int = 7
    date_min_reviews: int = 5
    date_min_share: float = 0.30
    similar_text_ratio: float = 0.75

    def __post_init__(self) -> None:
        if self.date_window_days < 1:
            raise ValueError("날짜 구간은 하루 이상이어야 합니다")
        if self.date_min_reviews < 1:
            raise ValueError("날짜 리뷰 수 기준은 1 이상이어야 합니다")
        if not 0 <= self.date_min_share <= 1:
            raise ValueError("날짜 리뷰 비율은 0과 1 사이여야 합니다")
        if not 0 <= self.similar_text_ratio <= 1:
            raise ValueError("문장 유사도 기준은 0과 1 사이여야 합니다")


DEFAULT_REVIEW_THRESHOLDS = ReviewTrustThresholds()


def analyze_date_bunching(
    reviews: pd.DataFrame,
    *,
    thresholds: ReviewTrustThresholds = DEFAULT_REVIEW_THRESHOLDS,
) -> pd.DataFrame:
    """매장마다 가장 리뷰가 몰린 날짜 구간과 의심 여부를 돌려준다."""
    if "place_id" not in reviews.columns:
        raise ValueError("리뷰 표에 'place_id' 열이 필요합니다")

    frame = reviews.copy()
    if "review_key" in frame.columns:
        frame = frame.drop_duplicates(subset=["review_key"], keep="first")
    if "visit_date" not in frame.columns:
        frame = add_visit_date_column(frame)
    else:
        frame["visit_date"] = pd.to_datetime(frame["visit_date"], errors="coerce")

    days = thresholds.date_window_days
    max_gap = pd.Timedelta(days=days - 1)
    rows: list[dict[str, object]] = []
    for place_id, group in frame.dropna(subset=["place_id"]).groupby("place_id", sort=False):
        dates = group["visit_date"].dropna().sort_values().reset_index(drop=True)
        count = len(dates)
        best_count = 0
        start = end = pd.NaT
        left = 0
        for right in range(count):
            while dates.iloc[right] - dates.iloc[left] > max_gap:
                left += 1
            in_window = right - left + 1
            if in_window > best_count:
                best_count = in_window
                start, end = dates.iloc[left], dates.iloc[right]

        share = best_count / count if count else 0.0
        rows.append(
            {
                "place_id": place_id,
                "dated_review_count": count,
                "cluster_review_count": best_count,
                "cluster_share": round(share, 4),
                "cluster_start": start,
                "cluster_end": end,
                "date_bunching_suspected": (
                    best_count >= thresholds.date_min_reviews
                    and share >= thresholds.date_min_share
                ),
            }
        )

    return pd.DataFrame(
        rows,
        columns=[
            "place_id", "dated_review_count", "cluster_review_count", "cluster_share",
            "cluster_start", "cluster_end", "date_bunching_suspected",
        ],
    )
