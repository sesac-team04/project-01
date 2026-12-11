"""리뷰 표시를 다양하게 고르고, 전체 리뷰에서 단어 수를 센다(워드클라우드)."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

import pandas as pd
from app.analysis.review_trust import DEFAULT_REVIEW_THRESHOLDS, ReviewTrustThresholds

_WORD_RE = re.compile(r"[가-힣]{2,}|[a-zA-Z]{2,}")


def select_diverse_reviews(
    reviews: pd.DataFrame,
    *,
    limit: int = 20,
    thresholds: ReviewTrustThresholds = DEFAULT_REVIEW_THRESHOLDS,
    similarity_threshold: float | None = None,
    text_column: str = "review_text",
) -> pd.DataFrame:
    """비슷한 문장은 하나만 남기고, 내용이 다른 리뷰를 우선 골라 돌려준다.

    최신 리뷰부터 살펴본다. ``limit``은 화면에 보여줄 최대 개수다.
    원본 리뷰 표는 바꾸지 않는다.
    """
    if limit < 0:
        raise ValueError("limit은 0 이상이어야 합니다")
    similarity_threshold = (
        thresholds.similar_text_ratio if similarity_threshold is None else similarity_threshold
    )
    if not 0 <= similarity_threshold <= 1:
        raise ValueError("similarity_threshold는 0과 1 사이여야 합니다")
    if text_column not in reviews.columns:
        raise ValueError(f"리뷰 표에 '{text_column}' 열이 필요합니다")
    if limit == 0 or reviews.empty:
        return reviews.iloc[0:0].copy()

    frame = reviews.copy()
    frame[text_column] = frame[text_column].fillna("").astype(str).str.strip()
    frame = frame[frame[text_column] != ""]
    if "visit_date" in frame.columns:
        frame = frame.sort_values("visit_date", ascending=False, na_position="last", kind="stable")
    frame = frame.drop_duplicates(subset=[text_column], keep="first")
    if frame.empty:
        return frame

    texts = frame[text_column].tolist()
    chosen: list[int] = []
    for index in range(len(texts)):
        is_too_similar = any(
            SequenceMatcher(None, texts[index], texts[selected]).ratio() >= similarity_threshold
            for selected in chosen
        )
        if not is_too_similar:
            chosen.append(index)
            if len(chosen) >= limit:
                break
    return frame.iloc[chosen].copy().reset_index(drop=True)


def build_word_cloud_terms(
    reviews: pd.DataFrame,
    *,
    text_column: str = "review_text",
    stopwords: set[str] | None = None,
    top_n: int = 100,
) -> pd.DataFrame:
    """전체 리뷰의 단어 횟수를 센다. 비슷한 리뷰도 빼지 않고 모두 반영한다."""
    if top_n < 1:
        raise ValueError("top_n은 1 이상이어야 합니다")
    if text_column not in reviews.columns:
        raise ValueError(f"리뷰 표에 '{text_column}' 열이 필요합니다")

    ignored = stopwords or set()
    counts: dict[str, int] = {}
    for text in reviews[text_column].dropna().astype(str):
        for word in _WORD_RE.findall(text.lower()):
            if word not in ignored:
                counts[word] = counts.get(word, 0) + 1

    rows = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:top_n]
    return pd.DataFrame(rows, columns=["word", "count"])
