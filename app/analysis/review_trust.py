"""리뷰 신호에 쓸 기준값과 날짜 몰림 계산."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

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
    similar_min_reviews: int = 5
    similar_min_share: float = 0.20
    score_date_penalty: int = 30
    score_similar_penalty: int = 30
    minimum_reviews_for_badge: int = 10
    badge_reliable_min: int = 80
    badge_caution_min: int = 50

    def __post_init__(self) -> None:
        if self.date_window_days < 1:
            raise ValueError("날짜 구간은 하루 이상이어야 합니다")
        if self.date_min_reviews < 1:
            raise ValueError("날짜 리뷰 수 기준은 1 이상이어야 합니다")
        if not 0 <= self.date_min_share <= 1:
            raise ValueError("날짜 리뷰 비율은 0과 1 사이여야 합니다")
        if not 0 <= self.similar_text_ratio <= 1:
            raise ValueError("문장 유사도 기준은 0과 1 사이여야 합니다")


        if self.similar_min_reviews < 1 or not 0 <= self.similar_min_share <= 1:
            raise ValueError("similar review threshold is invalid")
        if min(self.score_date_penalty, self.score_similar_penalty) < 0:
            raise ValueError("score penalties must be non-negative")
        if self.minimum_reviews_for_badge < 1:
            raise ValueError("minimum_reviews_for_badge must be positive")
        if not 0 <= self.badge_caution_min <= self.badge_reliable_min <= 100:
            raise ValueError("badge score thresholds must be ordered from 0 to 100")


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
#매장 신뢰도 점수와 배지
#100점에서 시작해 날짜 몰림과 비슷한 리뷰 신호가 각각 감지되면 30점씩 감점합니다. 리뷰가 10건 미만이면 점수 대신 데이터 부족을 표시하고, 나머지는 80점 이상 참고하기 좋음, 50~79점 확인 필요, 49점 이하 의심 신호 많음으로 나눔
    return pd.DataFrame(
        rows,
        columns=[
            "place_id", "dated_review_count", "cluster_review_count", "cluster_share",
            "cluster_start", "cluster_end", "date_bunching_suspected",
        ],
    )


def analyze_review_trust(
    reviews: pd.DataFrame,
    *,
    thresholds: ReviewTrustThresholds = DEFAULT_REVIEW_THRESHOLDS,
) -> pd.DataFrame:
    """매장별 두 신호를 계산해 점수와 배지까지 만든다."""
    if "place_id" not in reviews.columns or "review_text" not in reviews.columns:
        raise ValueError("리뷰 표에 place_id와 review_text 열이 필요합니다")

    frame = reviews.copy()
    if "review_key" in frame.columns:
        frame = frame.drop_duplicates(subset=["review_key"], keep="first")
    if "visit_date" not in frame.columns and "visit_date_raw" in frame.columns:
        frame = add_visit_date_column(frame)
    elif "visit_date" in frame.columns:
        frame["visit_date"] = pd.to_datetime(frame["visit_date"], errors="coerce")
    else:
        frame["visit_date"] = pd.NaT

    date_signals = analyze_date_bunching(frame, thresholds=thresholds).set_index("place_id")
    results: list[dict[str, object]] = []
    for place_id, group in frame.dropna(subset=["place_id"]).groupby("place_id", sort=False):
        texts = group["review_text"].fillna("").astype(str).str.strip()
        texts = [text for text in texts if text]
        representatives: list[str] = []
        similar_count = 0
        for text in texts:
            is_similar = any(
                SequenceMatcher(None, text, representative).ratio() >= thresholds.similar_text_ratio
                for representative in representatives
            )
            if is_similar:
                similar_count += 1
            else:
                representatives.append(text)

        review_count = len(texts)
        similar_share = similar_count / review_count if review_count else 0.0
        similar_flag = (
            similar_count >= thresholds.similar_min_reviews
            and similar_share >= thresholds.similar_min_share
        )
        date_flag = bool(date_signals.loc[place_id, "date_bunching_suspected"])
        enough_data = review_count >= thresholds.minimum_reviews_for_badge
        score = max(
            0,
            100
            - (thresholds.score_date_penalty if date_flag else 0)
            - (thresholds.score_similar_penalty if similar_flag else 0),
        )
        if not enough_data:
            badge, score_value = "데이터 부족", None
        elif score >= thresholds.badge_reliable_min:
            badge, score_value = "참고하기 좋음", score
        elif score >= thresholds.badge_caution_min:
            badge, score_value = "확인 필요", score
        else:
            badge, score_value = "의심 신호 많음", score

        results.append(
            {
                "place_id": place_id,
                "review_count": review_count,
                "date_bunching_suspected": date_flag,
                "similar_review_count": similar_count,
                "similar_review_share": round(similar_share, 4),
                "similar_reviews_suspected": similar_flag,
                "trust_score": score_value,
                "trust_badge": badge,
            }
        )

    return pd.DataFrame(results)
